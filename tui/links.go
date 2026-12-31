package main

import (
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"time"
)

// Link is one hand-over between two agents, taken from the logs.
type Link struct {
	T              time.Time
	Kind           string // TASK, MESSAGE, REPORT, FILE
	From, To       string // names
	FromKey, ToKey string // empty when that agent isn't in the snapshot
	Text           string
	Bytes          int
	Owner          string // key of the agent whose log holds Op
	Op             Op     // the full content
}

const maxLinks = 200

// boardRe finds task-board files (.claude/team/tasks/<id>/...) in shell commands; group 1 is a write operator.
var boardRe = regexp.MustCompile(`(>>?\s*|\btee\s+(?:-a\s+)?)?["']?[^\s"'<>|;&]*\bteam/(tasks/[\w./-]+\.(?:md|json))`)

type boardFile struct {
	name  string
	write bool
}

var heredocRe = regexp.MustCompile(`<<-?\s*["']?(\w+)["']?`)

// dropHeredocs removes heredoc bodies: they are data, and a path mentioned there wasn't opened.
func dropHeredocs(cmd string) string {
	var out []string
	end := ""
	for _, l := range strings.Split(cmd, "\n") {
		if end != "" {
			if strings.TrimSpace(l) == end {
				end = ""
			}
			continue
		}
		out = append(out, l)
		if m := heredocRe.FindStringSubmatch(l); m != nil {
			end = m[1]
		}
	}
	return strings.Join(out, "\n")
}

func boardFiles(cmd string) []boardFile {
	if !strings.Contains(cmd, "team/tasks/") {
		return nil
	}
	var out []boardFile
	for _, m := range boardRe.FindAllStringSubmatch(dropHeredocs(cmd), -1) {
		out = append(out, boardFile{m[2], m[1] != ""})
	}
	return out
}

type access struct {
	a     *Agent
	o     Op
	file  string
	write bool
}

func accesses(a *Agent, o Op) []access {
	switch {
	case o.Path != "" && (o.Kind == "read" || o.Kind == "edit"):
		return []access{{a, o, fileKey(o.Path), o.Kind == "edit"}}
	}
	var out []access
	for _, b := range o.Boards {
		out = append(out, access{a, o, b.name, b.write})
	}
	return out
}

// fileKey names a board file the same way however it was reached.
func fileKey(p string) string {
	p = strings.ReplaceAll(p, `\`, "/")
	if i := strings.Index(p, "team/tasks/"); i >= 0 {
		return p[i+len("team/"):]
	}
	return p
}

func links(agents []*Agent) []Link {
	byCall, byKey := map[string]*Agent{}, map[string]*Agent{}
	names := map[string]string{} // agent type -> name
	for _, a := range agents {
		byKey[a.Key] = a
		names[a.Type] = a.Name
		if a.CallID != "" {
			byCall[a.CallID] = a
		}
	}
	var out []Link
	var files []access
	send := func(kind string, from, to *Agent, name, text string, size int, owner *Agent, o Op) {
		l := Link{T: o.T, Kind: kind, From: from.Name, FromKey: from.Key, To: name, Text: text, Bytes: size, Owner: owner.Key, Op: o}
		if to != nil {
			l.To, l.ToKey = to.Name, to.Key
		}
		out = append(out, l)
	}
	for _, a := range agents {
		parent := byKey[a.Parent]
		for _, o := range a.Ops {
			switch {
			case o.Tool == "Agent" || o.Tool == "Task":
				typ, title, _ := strings.Cut(o.Text, ": ")
				send("TASK", a, byCall[o.ID], first(names[typ], typ), title, o.Size, a, o)
			case o.Tool == "SendMessage":
				to, body, _ := strings.Cut(o.Text, ": ")
				send("MESSAGE", a, recipient(agents, a, to), to, body, o.Size, a, o)
			case o.Kind == "handback" && parent != nil:
				send("REPORT", a, parent, "", oneLine(o.Detail), o.Size, a, o)
			}
			files = append(files, accesses(a, o)...)
		}
		if n := len(a.Ops); n > 0 && a.Sub && a.State == Finished && parent != nil && a.Ops[n-1].Kind == "say" {
			o := a.Ops[n-1] // the closing message is the report when there was no explicit hand-back
			send("REPORT", a, parent, "", o.Text, o.Size, a, o)
		}
	}

	// a file one agent wrote and another then read
	sort.SliceStable(files, func(i, j int) bool { return files[i].o.T.Before(files[j].o.T) })
	writer := map[string]*Agent{}
	given := map[string]bool{} // file + reader, until the file changes again
	for _, f := range files {
		if f.write {
			writer[f.file] = f.a
			for _, a := range agents {
				delete(given, f.file+"\x00"+a.Key)
			}
			continue
		}
		from, id := writer[f.file], f.file+"\x00"+f.a.Key
		if from == f.a || given[id] {
			continue
		}
		l := Link{T: f.o.T, Kind: "FILE", To: f.a.Name, ToKey: f.a.Key, Text: f.file, Bytes: f.o.Out, Owner: f.a.Key, Op: f.o}
		if from != nil {
			l.From, l.FromKey = from.Name, from.Key
		} else if filepath.Base(filepath.Dir(f.file)) == "handoff" { // handoff/<agent-id>.md names its author
			typ := strings.TrimSuffix(filepath.Base(f.file), ".md")
			if typ == f.a.Type {
				continue
			}
			l.From = first(names[typ], typ)
		} else {
			continue
		}
		given[id] = true
		out = append(out, l)
	}
	sort.SliceStable(out, func(i, j int) bool { return out[i].T.Before(out[j].T) })
	return out[max(0, len(out)-maxLinks):]
}

func recipient(agents []*Agent, from *Agent, to string) *Agent {
	if to == "" {
		return nil
	}
	var match *Agent
	for _, a := range agents {
		if a == from {
			continue
		}
		id := strings.TrimSuffix(strings.TrimPrefix(filepath.Base(a.Key), "agent-"), ".jsonl")
		switch {
		case id == to || a.Title == to || ((to == "main" || to == "parent") && a.Key == from.Root && from.Sub):
			return a
		case a.Type == to && a.Root == from.Root && match == nil:
			match = a
		}
	}
	return match
}
