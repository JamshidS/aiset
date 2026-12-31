package main

import (
	"encoding/json"
	"io/fs"
	"os"
	"path/filepath"
	"runtime"
	"sort"
	"strings"
	"sync/atomic"
	"syscall"
	"time"
)

type State int

const (
	Offline State = iota // the Claude process is gone
	Finished
	Ready   // open, waiting for the user's next request
	Stalled // should be working, but silent for a long time
	Thinking
	Running
	Delegating // waiting for its own agents
	Waiting    // needs the user: a question or an approval
)

func (s State) Active() bool { return s >= Thinking }

// Agent is an immutable view of one session or subagent, safe to hand to the UI.
type Agent struct {
	Key, Parent           string
	Sub                   bool
	Depth                 int
	Type, Name, Role      string
	Color                 string
	Team, Cwd, Branch     string
	Title, Prompt, Report string
	Model                 string
	State                 State
	Now                   string
	Since                 time.Time
	AssignedBy            string
	Started, Last         time.Time
	Tokens, Output, Ctx   int
	Cost                  float64
	ToolCount             int
	PID                   int
	Ops                   []Op
	Files                 []FileTouch
	Procs                 []Proc // processes started by this agent's own shell commands
	Host                  *Proc  // the Claude process it lives in; subagents share their session's
	Root                  string // key of the session at the top of its tree
	CallID                string // the Agent call that started it
}

type Snapshot struct {
	At     time.Time
	Agents []*Agent  // tree order: each session followed by its agents
	Links  []Link    // hand-overs between agents, oldest first
	HW     *Hardware // nil until the workspace view is open
}

type member struct{ ID, Name, Role, Color string }

type workspace struct {
	Team, Path string
	members    map[string]member
}

// session is one ~/.claude/sessions/<pid>.json, written by a running Claude Code.
type session struct {
	PID       int    `json:"pid"`
	SessionID string `json:"sessionId"`
	Cwd       string `json:"cwd"`
	Name      string `json:"name"`
	Agent     string `json:"agent"`
	Status    string `json:"status"`
	ProcStart string `json:"procStart"`
	StartedAt int64  `json:"startedAt"`
	StatusAt  int64  `json:"statusUpdatedAt"`
}

type Store struct {
	home, claude string
	window       time.Duration
	logs         map[string]*Transcript
	deep         atomic.Bool // also sample hardware and memory maps (the workspace view is open)
	probe        probe
	cold         map[string]time.Time // closed sessions outside the window: when to look again
}

func NewStore(home string, window time.Duration) *Store {
	claude := os.Getenv("CLAUDE_CONFIG_DIR")
	if claude == "" {
		claude = filepath.Join(home, ".claude")
	}
	return &Store{home: home, claude: claude, window: window, logs: map[string]*Transcript{}, cold: map[string]time.Time{}}
}

// aisetHome is aiset's own folder, as home() in src/aiset/registry.py finds it.
func aisetHome(home string) string {
	return first(os.Getenv("AISET_HOME"), filepath.Join(home, ".aiset"))
}

// workspaces reads aiset's own registry and each team's roster.
func (s *Store) workspaces() []workspace {
	var reg struct {
		Workspaces []workspace `json:"workspaces"`
	}
	b, err := os.ReadFile(filepath.Join(aisetHome(s.home), "workspaces.json"))
	if err != nil || json.Unmarshal(b, &reg) != nil {
		return nil
	}
	for i := range reg.Workspaces {
		w := &reg.Workspaces[i]
		w.members = map[string]member{}
		var roster struct {
			Members []member `json:"members"`
		}
		b, err := os.ReadFile(filepath.Join(w.Path, ".claude", "team", "roster.json"))
		if err == nil && json.Unmarshal([]byte(strings.TrimPrefix(string(b), "\ufeff")), &roster) == nil {
			for _, m := range roster.Members {
				m.Name, m.Role = clean(m.Name), clean(m.Role)
				w.members[m.ID] = m
			}
		}
	}
	return reg.Workspaces
}

func findWorkspace(ws []workspace, cwd string) *workspace {
	var best *workspace
	for i := range ws {
		if _, in := within(cwd, ws[i].Path); in && (best == nil || len(ws[i].Path) > len(best.Path)) {
			best = &ws[i]
		}
	}
	return best
}

// within returns path relative to dir, if it is inside. Windows paths differ in case and in the kind of slash.
func within(path, dir string) (string, bool) {
	p, d := path, strings.TrimRight(dir, "/")
	if runtime.GOOS == "windows" {
		p, d = filepath.ToSlash(p), strings.TrimRight(filepath.ToSlash(dir), "/")
		if len(p) < len(d) || !strings.EqualFold(p[:len(d)], d) {
			return path, false
		}
		d = p[:len(d)]
	}
	if dir == "" || (p != d && !strings.HasPrefix(p, d+"/")) {
		return path, false
	}
	return strings.TrimPrefix(p[len(d):], "/"), true
}

func (s *Store) sessions(procs procTable) map[string]session {
	out := map[string]session{}
	files, _ := filepath.Glob(filepath.Join(s.claude, "sessions", "*.json"))
	for _, f := range files {
		var v session
		b, err := os.ReadFile(f)
		if err != nil || json.Unmarshal(b, &v) != nil || v.SessionID == "" || !alive(v, procs) {
			continue
		}
		out[v.SessionID] = v
	}
	return out
}

func alive(v session, procs procTable) bool {
	if procs != nil {
		p, ok := procs[v.PID]
		return ok && sameProcess(v, p)
	}
	p, err := os.FindProcess(v.PID)
	if err != nil {
		return false
	}
	if runtime.GOOS == "windows" {
		return true
	}
	return p.Signal(syscall.Signal(0)) == nil
}

func (s *Store) discover(now time.Time, live map[string]session) []*Transcript {
	var out []*Transcript
	mains, _ := filepath.Glob(filepath.Join(s.claude, "projects", "*", "*.jsonl"))
	for _, path := range mains {
		id := strings.TrimSuffix(filepath.Base(path), ".jsonl")
		_, running := live[id]
		if !running && now.Before(s.cold[path]) {
			continue
		}
		type entry struct {
			path string
			mod  time.Time
		}
		var subs []entry
		st, err := os.Stat(path)
		if err != nil {
			continue
		}
		newest := st.ModTime()
		_ = filepath.WalkDir(filepath.Join(strings.TrimSuffix(path, ".jsonl"), "subagents"), func(p string, d fs.DirEntry, err error) error {
			if err != nil || d.IsDir() || !strings.HasPrefix(d.Name(), "agent-") || !strings.HasSuffix(p, ".jsonl") {
				return nil
			}
			if i, err := d.Info(); err == nil {
				subs = append(subs, entry{p, i.ModTime()})
				if i.ModTime().After(newest) {
					newest = i.ModTime()
				}
			}
			return nil
		})
		if !running && now.Sub(newest) > s.window {
			delete(s.logs, path)
			s.cold[path] = now.Add(15 * time.Second)
			continue
		}
		out = append(out, s.log(path, false, id))
		for _, e := range subs {
			if now.Sub(e.mod) <= s.window {
				out = append(out, s.log(e.path, true, id))
			}
		}
	}
	return out
}

func (s *Store) log(path string, sub bool, id string) *Transcript {
	t := s.logs[path]
	if t == nil {
		t = newTranscript(path, sub, id)
		s.logs[path] = t
	}
	return t
}

// Scan reads everything that changed and returns a fresh snapshot. Call it from one goroutine at a time.
func (s *Store) Scan() Snapshot {
	now := time.Now()
	procs := readProcs()
	s.probe.tick(procs, now)
	live := s.sessions(procs)
	ws := s.workspaces()
	logs := s.discover(now, live)

	mains := map[string]*Transcript{}
	callers := map[string]*Transcript{} // Agent tool call id -> the log that made it
	kept := logs[:0]
	for _, t := range logs {
		if t.refresh() != nil {
			continue
		}
		kept = append(kept, t)
		if !t.sub {
			mains[t.sessionID] = t
		}
		for _, o := range t.ops {
			if o.Kind == "delegate" {
				callers[o.ID] = t
			}
		}
	}

	agents := map[string]*Agent{}
	children := map[string][]*Agent{}
	var roots []*Agent
	for _, t := range kept {
		sess, running := live[t.sessionID]
		a := s.view(t, sess, running, ws, now)
		if t.sub {
			parent := callers[t.meta.ToolUseID]
			if parent == nil || parent == t {
				parent = mains[t.sessionID]
			}
			if parent != nil {
				a.Parent = parent.path
			}
			children[a.Parent] = append(children[a.Parent], a)
		} else {
			roots = append(roots, a)
		}
		agents[a.Key] = a
	}
	for id, v := range live { // just opened: no transcript yet
		if mains[id] == nil {
			t := newTranscript("session:"+id, false, id)
			t.cwd, t.started, t.last = v.Cwd, time.UnixMilli(v.StartedAt), time.UnixMilli(v.StartedAt)
			a := s.view(t, v, true, ws, now)
			agents[a.Key] = a
			roots = append(roots, a)
		}
	}

	var out []*Agent
	seen := map[string]bool{}
	var walk func(a *Agent, depth int) bool
	walk = func(a *Agent, depth int) bool {
		if seen[a.Key] {
			return false
		}
		seen[a.Key] = true
		a.Depth = depth
		out = append(out, a)
		kids := children[a.Key]
		order(kids)
		var busy []string
		for _, k := range kids {
			k.AssignedBy = a.Name
			if walk(k, depth+1) {
				busy = append(busy, k.Name)
			}
		}
		if len(busy) > 0 && (a.State == Ready || a.State == Stalled || (a.State == Running && openDelegation(a)) || (a.State == Thinking && turnEnded(a))) {
			a.State, a.Now = Delegating, strings.Join(uniq(busy), ", ")+T(" working, waiting for the result")
		}
		return a.State.Active()
	}
	order(roots)
	for _, r := range roots {
		at := len(out)
		walk(r, 0)
		for _, a := range out[at:] {
			a.Root = r.Key
		}
		if r.PID > 0 && procs != nil && r.State != Offline {
			s.assignProcs(out[at:], procs, now)
		}
	}
	// Delegation is known only after the walk, so order the session groups again with it.
	snap := Snapshot{At: now, Agents: regroup(out)}
	snap.Links = links(snap.Agents)
	if s.deep.Load() && procs != nil {
		snap.HW = s.probe.hardware(procs, now)
	}
	return snap
}

// turnEnded: the lead has said its piece and stays "busy" only because its background agents still run.
func turnEnded(a *Agent) bool { return len(a.Ops) > 0 && a.Ops[len(a.Ops)-1].Kind == "say" }

func openDelegation(a *Agent) bool {
	for i := len(a.Ops) - 1; i >= 0; i-- {
		if o := a.Ops[i]; !o.Done {
			return o.Kind == "delegate"
		}
	}
	return false
}

func uniq(in []string) []string {
	seen, out := map[string]bool{}, []string(nil)
	for _, s := range in {
		if !seen[s] {
			seen[s] = true
			out = append(out, s)
		}
	}
	return out
}

func rank(s State) int {
	switch {
	case s.Active():
		return 3
	case s == Ready || s == Stalled:
		return 2
	}
	return 1
}

// order sorts by activity, then start time, so rows don't jump on every log line.
func order(as []*Agent) {
	sort.SliceStable(as, func(i, j int) bool {
		if ri, rj := rank(as[i].State), rank(as[j].State); ri != rj {
			return ri > rj
		}
		if !as[i].Started.Equal(as[j].Started) {
			return as[i].Started.After(as[j].Started)
		}
		return as[i].Key < as[j].Key
	})
}

func regroup(flat []*Agent) []*Agent {
	groups := map[string][]*Agent{}
	var roots []*Agent
	var cur string
	for _, a := range flat {
		if a.Depth == 0 {
			cur = a.Key
			roots = append(roots, a)
		}
		groups[cur] = append(groups[cur], a)
	}
	order(roots)
	out := make([]*Agent, 0, len(flat))
	for _, r := range roots {
		out = append(out, groups[r.Key]...)
	}
	return out
}

func (s *Store) view(t *Transcript, sess session, running bool, ws []workspace, now time.Time) *Agent {
	a := &Agent{Key: t.path, Sub: t.sub, Cwd: first(t.cwd, sess.Cwd), Branch: t.branch, Title: t.title, Prompt: t.prompt,
		Report: t.report, Model: first(t.model, t.meta.Model), Started: t.started, Last: t.last, Tokens: t.tokens,
		Output: t.output, Ctx: t.context, Cost: t.cost, ToolCount: t.toolCount, PID: sess.PID, CallID: t.meta.ToolUseID}
	if t.sub {
		a.Type = first(t.meta.AgentType, "agent")
		a.Title = clean(first(t.meta.Description, oneLine(t.prompt)))
	} else {
		a.Type = first(sess.Agent, t.setting)
		a.Title = first(clean(sess.Name), t.title, oneLine(t.prompt), T("new session"))
	}
	w := findWorkspace(ws, first(sess.Cwd, t.cwd))
	a.Team = filepath.Base(first(sess.Cwd, t.cwd, "?"))
	if w != nil {
		a.Team = w.Team
		if m, ok := w.members[a.Type]; ok {
			a.Name, a.Role, a.Color = m.Name, m.Role, m.Color
		}
	}
	if a.Name == "" {
		a.Name = first(a.Type, "Claude")
	}
	a.Ops = make([]Op, len(t.ops))
	for i, o := range t.ops {
		a.Ops[i] = *o
	}
	for _, f := range t.files {
		a.Files = append(a.Files, *f)
	}
	sort.Slice(a.Files, func(i, j int) bool {
		if !a.Files[i].Last.Equal(a.Files[j].Last) {
			return a.Files[i].Last.After(a.Files[j].Last)
		}
		return a.Files[i].Path < a.Files[j].Path
	})
	a.State, a.Now, a.Since = t.state(sess, running, now)
	if a.Since.IsZero() { // nothing logged yet
		a.Since = first1(t.started, t.mtime, now)
	}
	return a
}

func first1(ts ...time.Time) time.Time {
	for _, t := range ts {
		if !t.IsZero() {
			return t
		}
	}
	return time.Time{}
}

const silence = 10 * time.Minute

func (t *Transcript) state(sess session, running bool, now time.Time) (State, string, time.Time) {
	var open *Op
	for _, o := range t.ops {
		if !o.Done {
			open = o
		}
	}
	lastText, since := "", t.last
	if n := len(t.ops); n > 0 {
		lastText = t.ops[n-1].Line()
	}
	if !running {
		if t.sub && t.finished(now) {
			return Finished, T("report delivered"), since
		}
		return Offline, first(lastText, T("session closed")), since
	}
	if t.sub {
		switch {
		case t.finished(now):
			return Finished, T("report delivered"), since
		case now.Sub(t.mtime) > silence:
			return Stalled, T("silent · last step: ") + lastText, since
		}
	} else {
		if sess.StatusAt > 0 {
			since = time.UnixMilli(sess.StatusAt)
		}
		if sess.Status == "waiting" || (open != nil && open.Kind == "ask") {
			if open != nil {
				if open.Kind != "ask" {
					return Waiting, T("waiting for your approval: ") + open.Line(), open.T
				}
				return Waiting, open.Line(), open.T
			}
			return Waiting, T("waiting for you"), since
		}
		if sess.Status != "busy" && !(sess.Status == "" && open != nil) {
			return Ready, T("ready for instructions"), since
		}
	}
	if open != nil {
		return Running, open.Line(), open.T
	}
	return Thinking, T("thinking"), since
}

func (t *Transcript) finished(now time.Time) bool {
	if t.meta.Finished {
		return true
	}
	if len(t.ops) == 0 {
		return false
	}
	o := t.ops[len(t.ops)-1]
	// Claude Code versions that don't record "finished": the closing message is the last thing in the log.
	return o.Kind == "handback" || (o.Kind == "say" && t.lastRole == "assistant" && len(t.open) == 0 && now.Sub(t.mtime) > time.Minute)
}
