package main

import (
	"encoding/json"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"testing"
	"time"

	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/x/ansi"
)

func put(t *testing.T, path, s string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(s), 0o644); err != nil {
		t.Fatal(err)
	}
}

func line(typ string, content any) string {
	b, _ := json.Marshal(map[string]any{"type": typ, "timestamp": time.Now().UTC().Format(time.RFC3339Nano), "cwd": "/w/shop",
		"message": map[string]any{"id": "m1", "model": "claude-opus-5-5", "content": content,
			"usage": map[string]int{"input_tokens": 100, "output_tokens": 10}}})
	return string(b) + "\n"
}

func call(id, name string, in map[string]any) string {
	return line("assistant", []any{map[string]any{"type": "tool_use", "id": id, "name": name, "input": in}})
}

// world: a live PM that assigned an engineer who is running a command.
func world(t *testing.T) (*Store, string) {
	home := t.TempDir()
	t.Setenv("CLAUDE_CONFIG_DIR", "")
	t.Setenv("AISET_HOME", "")
	ws := filepath.Join(home, "shop")
	put(t, filepath.Join(home, ".aiset/workspaces.json"), fmt.Sprintf(`{"workspaces":[{"team":"shop","path":%q}]}`, ws))
	put(t, filepath.Join(ws, ".claude/team/roster.json"), `{"members":[{"id":"pm","name":"Boss"},{"id":"api","name":"Ada","role":"Engineer","color":"#22c55e"}]}`)
	put(t, filepath.Join(home, ".claude/sessions/1.json"),
		fmt.Sprintf(`{"pid":%d,"sessionId":"s1","cwd":%q,"agent":"pm","status":"busy","name":"Fix"}`, os.Getpid(), ws))
	p := filepath.Join(home, ".claude/projects/x")
	put(t, p+"/s1.jsonl", line("user", "fix it")+call("t1", "Agent", map[string]any{"subagent_type": "api", "description": "Fix login", "prompt": "Do it"}))
	sub := p + "/s1/subagents/agent-a.jsonl"
	put(t, strings.TrimSuffix(sub, ".jsonl")+".meta.json", `{"agentType":"api","description":"Fix login","toolUseId":"t1"}`)
	put(t, sub, line("user", "Do it")+call("b1", "Bash", map[string]any{"command": "go test ./...\x1b[2J", "description": "Run tests"}))
	return NewStore(home, time.Hour), sub
}

func TestLiveTreeAndIncrementalResult(t *testing.T) {
	s, sub := world(t)
	got := s.Scan().Agents
	if len(got) != 2 {
		t.Fatalf("agents: %d", len(got))
	}
	pm, ada := got[0], got[1]
	if pm.Name != "Boss" || pm.State != Delegating || pm.Team != "shop" {
		t.Errorf("pm: %s %v %s", pm.Name, pm.State, pm.Team)
	}
	if ada.Name != "Ada" || ada.State != Running || ada.AssignedBy != "Boss" || ada.Now != "go test ./..." {
		t.Errorf("ada: %+v", ada)
	}
	if ada.Tokens != 110 {
		t.Errorf("tokens: %d", ada.Tokens)
	}

	res := line("user", []any{map[string]any{"type": "tool_result", "tool_use_id": "b1", "content": "FAIL", "is_error": true}})
	f, _ := os.OpenFile(sub, os.O_APPEND|os.O_WRONLY, 0)
	defer f.Close()
	f.WriteString(res[:40]) // a half-written line must not be lost
	if o := s.Scan().Agents[1].Ops[1]; o.Done {
		t.Error("done on half a line")
	}
	f.WriteString(res[40:])
	a := s.Scan().Agents[1]
	if o := a.Ops[1]; !o.Done || !o.Err || o.Output != "FAIL" {
		t.Errorf("op: %+v", o)
	}
	if a.State != Thinking {
		t.Errorf("state: %v", a.State)
	}
	f.WriteString(call("h", "SubagentHandback", map[string]any{"message": "All good"}))
	got = s.Scan().Agents
	if got[1].State != Finished || got[1].Report != "All good" {
		t.Errorf("finished: %v %q", got[1].State, got[1].Report)
	}
}

func TestLeadWithBackgroundAgentIsDelegating(t *testing.T) {
	s, _ := world(t)
	f, _ := os.OpenFile(filepath.Join(s.claude, "projects/x/s1.jsonl"), os.O_APPEND|os.O_WRONLY, 0)
	defer f.Close()
	f.WriteString(line("user", []any{map[string]any{"type": "tool_result", "tool_use_id": "t1", "content": "started"}}))
	if a := s.Scan().Agents[0]; a.State != Thinking {
		t.Errorf("mid-turn: %v", a.State)
	}
	f.WriteString(line("assistant", []any{map[string]any{"type": "text", "text": "Ada is on it"}}))
	if a := s.Scan().Agents[0]; a.State != Delegating {
		t.Errorf("turn ended: %v", a.State)
	}
}

func TestDeadSessionIsOffline(t *testing.T) {
	s, _ := world(t)
	put(t, filepath.Join(s.claude, "sessions/1.json"), `{"pid":999999999,"sessionId":"s1","status":"busy"}`)
	for _, a := range s.Scan().Agents {
		if a.State != Offline {
			t.Errorf("%s: %v", a.Name, a.State)
		}
	}
}

func TestEveryScreenFitsTheTerminal(t *testing.T) {
	s, _ := world(t)
	s.deep.Store(true)
	s.Scan()
	snap := s.Scan()
	for _, size := range [][2]int{{70, 18}, {100, 30}, {180, 50}} {
		u := newUI(s)
		u.Update(tea.WindowSizeMsg{Width: size[0], Height: size[1]})
		u.Update(snapMsg(snap))
		for _, k := range []string{"", "t", "j", "2", "3", "4", "1", "l", "enter", "esc", "?", "x", "a", "a", "o", "j", "tab", "k", "enter", "esc", "tab", "enter", "o", "/", "z", "enter"} {
			switch k {
			case "":
			case "tab":
				u.Update(tea.KeyMsg{Type: tea.KeyTab})
			case "enter":
				u.Update(tea.KeyMsg{Type: tea.KeyEnter})
			case "esc":
				u.Update(tea.KeyMsg{Type: tea.KeyEsc})
			default:
				u.Update(tea.KeyMsg{Type: tea.KeyRunes, Runes: []rune(k)})
			}
			rows := strings.Split(u.View(), "\n")
			if len(rows) != size[1] {
				t.Errorf("%v after %q: %d rows", size, k, len(rows))
			}
			for _, r := range rows {
				if w := ansi.StringWidth(r); w != size[0] {
					t.Errorf("%v after %q: width %d: %q", size, k, w, ansi.Strip(r))
				}
			}
		}
	}
}

func TestLinksBetweenAgents(t *testing.T) {
	at := time.Now()
	op := func(sec int, o Op) Op { o.T = at.Add(time.Duration(sec) * time.Second); return o }
	h := "/w/.claude/team/tasks/2026-01-01-x/handoff/api.md"
	pm := &Agent{Key: "pm", Root: "pm", Type: "pm", Name: "Boss", Ops: []Op{
		op(0, Op{ID: "t1", Tool: "Agent", Kind: "delegate", Text: "api: Fix: login", Size: 9}),
		op(5, Op{Tool: "Bash", Kind: "shell", Boards: boardFiles("cat " + h), Out: 42}),
		op(6, Op{Tool: "Read", Kind: "read", Path: h}), // same version again: one hand-over
	}}
	ada := &Agent{Key: "ada", Parent: "pm", Root: "pm", Sub: true, Type: "api", Name: "Ada", CallID: "t1", Ops: []Op{
		op(2, Op{Tool: "Bash", Kind: "shell", Boards: boardFiles("cat > " + h + " <<X")}),
		op(3, Op{Tool: "SendMessage", Kind: "delegate", Text: "main: hi"}),
		op(4, Op{Tool: "SubagentHandback", Kind: "handback", Detail: "done"}),
	}}
	var got []string
	for _, l := range links([]*Agent{pm, ada}) {
		got = append(got, l.Kind+" "+l.FromKey+">"+l.ToKey+" "+l.Text)
	}
	want := "TASK pm>ada Fix: login|MESSAGE ada>pm hi|REPORT ada>pm done|FILE ada>pm tasks/2026-01-01-x/handoff/api.md"
	if strings.Join(got, "|") != want {
		t.Errorf("got  %s\nwant %s", strings.Join(got, "|"), want)
	}
}

func TestShellBelongsToTheAgentThatRanIt(t *testing.T) {
	pm := &Agent{Name: "pm", Ops: []Op{{Tool: "Bash", Detail: "# d\ngit status --short"}}}
	ada := &Agent{Name: "ada", Ops: []Op{{Tool: "Bash", Detail: "echo 'a b' && go test ./..."}, {Tool: "Bash", Detail: "npm run build", Done: true}}}
	g := []*Agent{pm, ada}
	for shell, want := range map[string]*Agent{
		`bash -c source shell-snapshots/x && eval 'echo '"'"'a b'"'"' && go test ./...'`: ada,
		`bash -c source shell-snapshots/x && eval 'git status --short'`:                  pm,
		`bash -c source shell-snapshots/x && eval 'npm run build'`:                       pm, // finished: not hers any more
	} {
		if got := ownerOf(shell, g); got != want {
			t.Errorf("%s -> %s", shell, got.Name)
		}
	}
}

func TestSmapsKeepsWritableAreas(t *testing.T) {
	got := parseSmaps(strings.NewReader(`00400000-00500000 r-xp 00000000 103:02 7 /usr/bin/x
Rss:                 900 kB
7f00a000-7f00c000 rw-p 00000000 00:00 0 
Size:                  8 kB
Rss:                   4 kB
55d0-55e0 rw-p 00000000 00:00 0                          [heap]
Rss:                  12 kB
`))
	if len(got) != 2 || got[0].Start != 0x7f00a000 || got[0].RSS != 4096 || got[0].Name != "anon" || got[1].Name != "[heap]" || got[1].RSS != 12288 {
		t.Errorf("%+v", got)
	}
}

func TestHeredocBodyIsNotAFileAccess(t *testing.T) {
	got := boardFiles("cat > /w/team/tasks/a/handoff/api.md <<'E'\nsee /w/team/tasks/a/brief.md\nE\ncat /w/team/tasks/a/log.md")
	if len(got) != 2 || !got[0].write || got[0].name != "tasks/a/handoff/api.md" || got[1].write || got[1].name != "tasks/a/log.md" {
		t.Errorf("%+v", got)
	}
}

func TestLanguages(t *testing.T) {
	s, _ := world(t)
	turkish.Store(false)
	defer turkish.Store(false)
	shows := func(want string) {
		t.Helper()
		u := newUI(s)
		u.Update(tea.WindowSizeMsg{Width: 150, Height: 40})
		u.Update(snapMsg(s.Scan()))
		if v := ansi.Strip(u.View()); !strings.Contains(v, want) {
			t.Errorf("no %q in\n%s", want, v)
		}
	}
	shows("AGENTS")
	toggleLang(s.home)
	shows("AJANLAR")
	turkish.Store(false)
	loadLang(s.home)
	shows("AJANLAR") // remembered
	toggleLang(s.home)
	shows("AWAITING TEAM")
}

// Every text the code passes to T, and every constant drawn through it, has a translation;
// no Turkish is left outside the table.
func TestEveryTextIsTranslated(t *testing.T) {
	need := append(append([]string{}, tabs...), modes...)
	for _, s := range stateName {
		need = append(need, s)
	}
	for k := range linkColor {
		need = append(need, k)
	}
	files, _ := filepath.Glob("*.go")
	call := regexp.MustCompile(`(?:\bT\(|Verb(?:, op\.\w+)* = (?:"\w+", )?)("[^"]+")`)
	for _, f := range files {
		if strings.HasSuffix(f, "_test.go") || f == "lang.go" {
			continue
		}
		b, _ := os.ReadFile(f)
		for _, m := range call.FindAllStringSubmatch(string(b), -1) {
			s, _ := strconv.Unquote(m[1])
			need = append(need, s)
		}
		for i, l := range strings.Split(string(b), "\n") {
			if strings.ContainsAny(strings.ReplaceAll(l, "Türkçe", ""), "çğıöşüÇĞİÖŞÜ") {
				t.Errorf("%s:%d: %s", f, i+1, l)
			}
		}
	}
	for _, l := range helpLines {
		if l != "" && !strings.HasPrefix(l, "t  ") {
			need = append(need, l)
		}
	}
	for _, s := range need {
		if tr[s] == "" {
			t.Errorf("no Turkish for %q", s)
		}
	}
	for en, v := range tr {
		if strings.Count(en, "%") != strings.Count(v, "%") {
			t.Errorf("format differs: %q / %q", en, v)
		}
	}
}

func TestHiding(t *testing.T) {
	s, _ := world(t)
	u := newUI(s)
	u.Update(tea.WindowSizeMsg{Width: 150, Height: 40})
	u.Update(snapMsg(s.Scan()))
	press := func(k string) { u.Update(tea.KeyMsg{Type: tea.KeyRunes, Runes: []rune(k)}) }
	press("o")
	u.Update(tea.KeyMsg{Type: tea.KeyTab})
	press("x")
	u = newUI(s) // remembered by a new run
	u.Update(snapMsg(s.Scan()))
	if len(u.snap.Links) != 0 || len(u.snap.Agents) != 2 {
		t.Errorf("hand-over: %d links, %d agents", len(u.snap.Links), len(u.snap.Agents))
	}
	press("x")
	u.Update(snapMsg(s.Scan()))
	if len(u.snap.Agents) != 0 {
		t.Errorf("session: %d agents", len(u.snap.Agents))
	}
	press("X")
	u.Update(snapMsg(s.Scan()))
	if len(u.snap.Links) != 1 || len(u.snap.Agents) != 2 {
		t.Errorf("shown again: %d links, %d agents", len(u.snap.Links), len(u.snap.Agents))
	}
}

func TestAisetHome(t *testing.T) {
	s, _ := world(t)
	dir := filepath.Join(t.TempDir(), "aiset")
	put(t, filepath.Join(dir, "workspaces.json"), `{"workspaces":[{"team":"elsewhere","path":"/w"}]}`)
	t.Setenv("AISET_HOME", dir)
	if w := s.workspaces(); len(w) != 1 || w[0].Team != "elsewhere" {
		t.Errorf("workspaces: %+v", w)
	}
	turkish.Store(false)
	defer turkish.Store(false)
	toggleLang(s.home)
	newUI(s).hide("a")
	if l, h := text(filepath.Join(dir, "floor-lang")), text(filepath.Join(dir, "floor-hidden")); l != "tr" || h != "a" {
		t.Errorf("saved language %q, hidden %q", l, h)
	}
}

// The price table is a copy of the one in core.py; this fails when they drift apart.
func TestPricesMatchCore(t *testing.T) {
	src, err := os.ReadFile("../src/aiset/core.py")
	if err != nil {
		t.Fatal(err)
	}
	_, table, _ := strings.Cut(string(src), "\nPRICES = {")
	table, _, _ = strings.Cut(table, "\n}")
	rows := regexp.MustCompile(`"(claude-[^"]+)": \(([^)]+)\)`).FindAllStringSubmatch(table, -1)
	if len(rows) == 0 || len(rows) != len(prices) {
		t.Errorf("%d rows in core.py, %d here", len(rows), len(prices))
	}
	million := make([]usage, 5) // a million tokens of each kind costs the listed rate
	million[0].Input, million[1].Output, million[2].Read, million[3].Write, million[4].Write = 1e6, 1e6, 1e6, 1e6, 1e6
	million[4].Creation.H1 = 1e6
	for _, r := range rows {
		for i, v := range strings.Split(r[2], ",") {
			want, err := strconv.ParseFloat(strings.TrimSpace(v), 64)
			if err != nil {
				t.Fatal(err)
			}
			if r[1] == "claude-haiku-5-5" && i != 1 {
				want *= 5 // over the long-prompt limit
			}
			if got := cost(r[1]+"-20260101", million[i]); math.Abs(got-want) > 1e-9 {
				t.Errorf("%s, rate %d: %v, want %v", r[1], i, got, want)
			}
		}
	}
	for family, want := range map[string]string{"fable": "claude-fable-5-1", "sonnet": "claude-sonnet-5-5", "haiku": "claude-haiku-5-5", "opus": "claude-opus-5-5"} {
		if got := familyPrices[family].prefix; got != want {
			t.Errorf("%s falls back to %q, want %q", family, got, want)
		}
	}
}
