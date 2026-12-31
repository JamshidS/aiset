package main

import (
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

// Hidden rows are only left out of the display; the logs they come from are never touched.
// Each line of the file is a session's key, or the id of one hand-over.
func hiddenFile(home string) string { return filepath.Join(aisetHome(home), "floor-hidden") }

func loadHidden(home string) map[string]bool {
	out := map[string]bool{}
	for _, l := range strings.Split(text(hiddenFile(home)), "\n") {
		if l != "" {
			out[l] = true
		}
	}
	return out
}

func (l Link) id() string {
	return l.Owner + "|" + l.Kind + "|" + first(l.Op.ID, strconv.FormatInt(l.T.UnixNano(), 10))
}

func (u *UI) hide(id string) {
	if id == "" || u.hidden[id] {
		return
	}
	u.hidden[id] = true
	path := hiddenFile(u.store.home)
	_ = os.MkdirAll(filepath.Dir(path), 0o755)
	if f, err := os.OpenFile(path, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600); err == nil {
		_, _ = f.WriteString(id + "\n")
		f.Close()
	}
	u.snap = u.shown(u.snap)
	u.link = max(0, min(u.link, len(u.snap.Links)-1))
	u.keepOp("")
}

// unhideAll takes effect with the next scan.
func (u *UI) unhideAll() {
	u.hidden = map[string]bool{}
	_ = os.Remove(hiddenFile(u.store.home))
}

func (u *UI) shown(s Snapshot) Snapshot {
	if len(u.hidden) == 0 {
		return s
	}
	gone := map[string]bool{}
	var agents []*Agent
	for _, a := range s.Agents {
		if u.hidden[a.Root] {
			gone[a.Key] = true
		} else {
			agents = append(agents, a)
		}
	}
	var links []Link
	for _, l := range s.Links {
		if !u.hidden[l.id()] && !gone[l.FromKey] && !gone[l.ToKey] {
			links = append(links, l)
		}
	}
	s.Agents, s.Links = agents, links
	return s
}

// text returns a small file's content, or nothing.
func text(path string) string {
	b, _ := os.ReadFile(path)
	return strings.TrimSpace(string(b))
}
