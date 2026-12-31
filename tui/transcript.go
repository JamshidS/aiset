package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"
	"unicode"

	"github.com/charmbracelet/x/ansi"
)

// Op is one thing an agent did: a tool call (with its result), a message, or an instruction it received.
type Op struct {
	ID     string
	T, End time.Time
	Kind   string // shell test read edit search web delegate ask tool say user handback
	Tool   string
	Verb   string // English phrase around Text, with one %s; translated when drawn
	Text   string // one line
	Detail string // full command, diff or message
	Output string // tool result, capped
	Done   bool
	Err    bool
	Bg     bool        // shell command left running in the background
	Path   string      // file a Read/Edit/Write touched
	Boards []boardFile // task-board files a shell command read or wrote
	Size   int         // bytes of Detail before it was capped
	Out    int         // bytes of Output before it was capped
}

// Line is the op in the current language.
func (o Op) Line() string {
	if o.Verb == "" {
		return o.Text
	}
	return fmt.Sprintf(T(o.Verb), o.Text)
}

func (o Op) IsTool() bool { return o.Tool != "" }

func (o Op) Duration(now time.Time) time.Duration {
	if o.Done {
		return o.End.Sub(o.T)
	}
	return now.Sub(o.T)
}

type usage struct {
	Input    int `json:"input_tokens"`
	Output   int `json:"output_tokens"`
	Read     int `json:"cache_read_input_tokens"`
	Write    int `json:"cache_creation_input_tokens"`
	Creation struct {
		H1 int `json:"ephemeral_1h_input_tokens"`
	} `json:"cache_creation"`
}

type tokenRow struct {
	total int
	out   int
	cost  float64
}

type subMeta struct {
	AgentType   string `json:"agentType"`
	Description string `json:"description"`
	ToolUseID   string `json:"toolUseId"`
	Model       string `json:"model"`
	Finished    bool   `json:"finished"`
}

const (
	maxOps    = 500
	maxOutput = 12 * 1024
	maxDetail = 24 * 1024
)

// Transcript is one Claude Code log, read incrementally: only appended bytes are parsed on a refresh.
type Transcript struct {
	path      string
	sub       bool
	sessionID string // the session a subagent belongs to; its own id for a session
	meta      subMeta
	offset    int64
	mtime     time.Time

	setting, title, prompt, report string
	cwd, branch, model             string
	started, last                  time.Time
	lastRole                       string
	ops                            []*Op
	open                           map[string]*Op
	usage                          map[string]tokenRow
	tokens, output, context        int
	cost                           float64
	toolCount                      int
	files                          map[string]*FileTouch
}

// FileTouch counts what an agent did to one file.
type FileTouch struct {
	Path         string
	Reads, Edits int
	Last         time.Time
}

func newTranscript(path string, sub bool, session string) *Transcript {
	return &Transcript{path: path, sub: sub, sessionID: session, open: map[string]*Op{},
		usage: map[string]tokenRow{}, files: map[string]*FileTouch{}}
}

type record struct {
	Type      string    `json:"type"`
	Setting   string    `json:"agentSetting"`
	AITitle   string    `json:"aiTitle"`
	Timestamp time.Time `json:"timestamp"`
	UUID      string    `json:"uuid"`
	IsMeta    bool      `json:"isMeta"`
	Cwd       string    `json:"cwd"`
	Branch    string    `json:"gitBranch"`
	Message   struct {
		ID      string          `json:"id"`
		Model   string          `json:"model"`
		Usage   *usage          `json:"usage"`
		Content json.RawMessage `json:"content"`
	} `json:"message"`
}

type block struct {
	Type      string          `json:"type"`
	Text      string          `json:"text"`
	Thinking  string          `json:"thinking"`
	ID        string          `json:"id"`
	Name      string          `json:"name"`
	Input     json.RawMessage `json:"input"`
	ToolUseID string          `json:"tool_use_id"`
	Content   json.RawMessage `json:"content"`
	IsError   bool            `json:"is_error"`
}

var wanted = [][]byte{[]byte(`"type":"user"`), []byte(`"type":"assistant"`), []byte(`"type":"agent-setting"`), []byte(`"type":"ai-title"`)}

func (t *Transcript) unchanged() bool {
	st, err := os.Stat(t.path)
	return err == nil && st.Size() == t.offset
}

func (t *Transcript) refresh() error {
	if t.sub && !(t.meta.Finished && t.unchanged()) {
		if b, err := os.ReadFile(strings.TrimSuffix(t.path, ".jsonl") + ".meta.json"); err == nil {
			var m subMeta
			if json.Unmarshal(b, &m) == nil {
				t.meta = m
			}
		}
	}
	st, err := os.Stat(t.path)
	if err != nil {
		return err
	}
	t.mtime = st.ModTime()
	if st.Size() < t.offset { // rewritten: start over
		n := newTranscript(t.path, t.sub, t.sessionID)
		n.meta, n.mtime = t.meta, t.mtime
		*t = *n
	}
	if st.Size() == t.offset {
		return nil
	}
	f, err := os.Open(t.path)
	if err != nil {
		return err
	}
	defer f.Close()
	if _, err = f.Seek(t.offset, io.SeekStart); err != nil {
		return err
	}
	data, err := io.ReadAll(f)
	if err != nil {
		return err
	}
	end := bytes.LastIndexByte(data, '\n') // a half-written last line waits for the next refresh
	if end < 0 {
		return nil
	}
	t.offset += int64(end + 1)
	for _, line := range bytes.Split(data[:end], []byte{'\n'}) {
		if bytes.HasPrefix(line, []byte(`{"type":"api-request`)) {
			continue
		}
		for _, w := range wanted {
			if bytes.Contains(line, w) {
				t.parse(line)
				break
			}
		}
	}
	return nil
}

func (t *Transcript) parse(line []byte) {
	var r record
	if json.Unmarshal(line, &r) != nil {
		return
	}
	switch r.Type {
	case "agent-setting":
		t.setting = r.Setting
		return
	case "ai-title":
		if r.AITitle != "" {
			t.title = oneLine(r.AITitle)
		}
		return
	case "user", "assistant":
	default:
		return
	}
	if r.Cwd != "" {
		t.cwd = r.Cwd
	}
	if r.Branch != "" && r.Branch != "HEAD" {
		t.branch = r.Branch
	}
	if t.started.IsZero() {
		t.started = r.Timestamp
	}
	if r.Type == "assistant" {
		t.takeUsage(r)
	}
	var blocks []block
	var s string
	if json.Unmarshal(r.Message.Content, &s) == nil {
		blocks = []block{{Type: "text", Text: s}}
	} else if json.Unmarshal(r.Message.Content, &blocks) != nil {
		return
	}
	for _, b := range blocks {
		switch {
		case r.Type == "user" && b.Type == "tool_result":
			t.finish(b, r.Timestamp)
		case r.Type == "user" && b.Type == "text":
			text := clean(b.Text)
			if r.IsMeta || strings.TrimSpace(text) == "" || strings.HasPrefix(strings.TrimSpace(text), "<") {
				continue
			}
			if t.sub && t.prompt == "" {
				t.prompt = text
			} else if !t.sub {
				t.prompt = text // what the session is working on now
			}
			t.add(&Op{T: r.Timestamp, End: r.Timestamp, Kind: "user", Text: oneLine(text), Detail: text, Done: true})
		case r.Type == "assistant" && b.Type == "tool_use":
			op := describe(b.Name, b.Input)
			op.ID, op.T = b.ID, r.Timestamp
			t.toolCount++
			t.touch(b, r.Timestamp)
			if b.Name == "SubagentHandback" {
				t.report = op.Detail
			}
			t.open[b.ID] = op
			t.add(op)
		case r.Type == "assistant" && b.Type == "text" && strings.TrimSpace(b.Text) != "":
			text := clean(b.Text)
			t.report = text
			t.add(&Op{T: r.Timestamp, End: r.Timestamp, Kind: "say", Text: oneLine(text), Detail: text, Done: true})
		case r.Type == "assistant" && b.Type == "thinking":
		default:
			continue
		}
		t.last, t.lastRole = r.Timestamp, r.Type
	}
}

func (t *Transcript) add(o *Op) {
	o.Size = len(o.Detail)
	o.Detail = limit(o.Detail, maxDetail)
	t.ops = append(t.ops, o)
	if len(t.ops) > maxOps {
		t.ops = append([]*Op(nil), t.ops[len(t.ops)-maxOps:]...)
	}
}

func (t *Transcript) finish(b block, at time.Time) {
	op := t.open[b.ToolUseID]
	if op == nil {
		return
	}
	delete(t.open, b.ToolUseID)
	op.Done, op.End, op.Err = true, at, b.IsError
	text := clean(resultText(b.Content))
	op.Out, op.Output = len(text), limit(text, maxOutput)
	if isShell(op.Tool) && strings.HasPrefix(op.Output, "Command running in background") {
		op.Bg = true
	}
}

func resultText(raw json.RawMessage) string {
	var s string
	if json.Unmarshal(raw, &s) == nil {
		return s
	}
	var parts []block
	if json.Unmarshal(raw, &parts) != nil {
		return ""
	}
	var out []string
	for _, p := range parts {
		if p.Text != "" {
			out = append(out, p.Text)
		} else if p.Type != "" {
			out = append(out, "["+p.Type+"]")
		}
	}
	return strings.Join(out, "\n")
}

func (t *Transcript) takeUsage(r record) {
	u := r.Message.Usage
	if u == nil || !strings.HasPrefix(r.Message.Model, "claude") {
		return
	}
	id := r.Message.ID
	if id == "" {
		id = r.UUID
	}
	row := tokenRow{total: u.Input + u.Output + u.Read + u.Write, out: u.Output, cost: cost(r.Message.Model, *u)}
	old := t.usage[id] // a message is logged once per content block
	t.tokens += row.total - old.total
	t.output += row.out - old.out
	t.cost += row.cost - old.cost
	t.usage[id] = row
	t.context = u.Input + u.Read + u.Write
	t.model = r.Message.Model
}

func (t *Transcript) touch(b block, at time.Time) {
	switch b.Name {
	case "Read", "Edit", "Write", "NotebookEdit":
	default:
		return
	}
	in := inputs(b.Input)
	p := first(in.str("file_path"), in.str("notebook_path"))
	if p == "" {
		return
	}
	f := t.files[p]
	if f == nil {
		f = &FileTouch{Path: p}
		t.files[p] = f
	}
	if b.Name == "Read" {
		f.Reads++
	} else {
		f.Edits++
	}
	f.Last = at
}

// ---- prices: same table as src/aiset/core.py; input, output, cache read, cache write 5m, cache write 1h ----

type price struct {
	prefix             string
	in, out, r, w5, w1 float64
}

// Longest prefix first.
var prices = []price{
	{"claude-fable-5-1", 10, 50, 0.25, 12.5, 20}, {"claude-fable-5", 10, 50, 1, 12.5, 20},
	{"claude-opus-5-5", 4, 20, 0.20, 5, 8}, {"claude-opus-5", 5, 25, 0.50, 6.25, 10},
	{"claude-sonnet-5-5", 2, 10, 0.20, 2.5, 4}, {"claude-sonnet-5", 2, 10, 0.20, 2.5, 4},
	{"claude-haiku-5-5", 0.10, 0.50, 0.01, 0.125, 0.20},
	{"claude-opus-4-8", 5, 25, 0.50, 6.25, 10}, {"claude-opus-4-7", 5, 25, 0.50, 6.25, 10},
	{"claude-opus-4-6", 5, 25, 0.50, 6.25, 10}, {"claude-sonnet-4-6", 3, 15, 0.30, 3.75, 6},
	{"claude-haiku-4-5", 1, 5, 0.10, 1.25, 2},
}

// Models missing from the table are priced as their family's newest known model, so the total is an estimate.
var familyPrices = map[string]price{"fable": listed("claude-fable-5-1"), "opus": listed("claude-opus-5-5"),
	"sonnet": listed("claude-sonnet-5-5"), "haiku": listed("claude-haiku-5-5")}

// listed returns the model's row in the table, or an empty one.
func listed(model string) price {
	for _, p := range prices {
		if strings.HasPrefix(model, p.prefix) {
			return p
		}
	}
	return price{}
}

func cost(model string, u usage) float64 {
	p := listed(model)
	for f, fp := range familyPrices {
		if p.prefix == "" && strings.Contains(model, f) {
			p = fp
		}
	}
	if p.prefix == "claude-haiku-5-5" && u.Input+u.Read+u.Write > 100_000 { // long-prompt rate
		p = price{"", 0.50, 2.50, 0.05, 0.625, 1}
	}
	w5 := u.Write - u.Creation.H1
	return (float64(u.Input)*p.in + float64(u.Output)*p.out + float64(u.Read)*p.r + float64(w5)*p.w5 + float64(u.Creation.H1)*p.w1) / 1e6
}

// ---- tool calls ----

type fields map[string]any

func inputs(raw json.RawMessage) fields {
	var f fields
	_ = json.Unmarshal(raw, &f)
	return f
}

func (f fields) str(k string) string {
	s, _ := f[k].(string)
	return clean(s)
}

func first(ss ...string) string {
	for _, s := range ss {
		if s != "" {
			return s
		}
	}
	return ""
}

var testRe = regexp.MustCompile(`\b(pytest|jest|vitest|npm (run )?test|go test|cargo test|tsc|ruff|eslint|lint)\b`)

func describe(name string, raw json.RawMessage) *Op {
	in := inputs(raw)
	file := first(in.str("file_path"), in.str("notebook_path"))
	op := &Op{Tool: name, Kind: "tool", Path: file}
	base := filepath.Base(file)
	switch name {
	case "Bash", "PowerShell":
		cmd := in.str("command")
		op.Kind, op.Text, op.Detail = "shell", oneLine(cmd), cmd
		op.Boards = boardFiles(cmd)
		if name == "PowerShell" {
			op.Boards = boardFiles(strings.ReplaceAll(cmd, `\`, "/"))
		}
		if testRe.MatchString(cmd) {
			op.Kind = "test"
		}
		if d := in.str("description"); d != "" {
			op.Detail = "# " + d + "\n" + cmd
		}
	case "Read":
		op.Kind, op.Verb, op.Text, op.Detail = "read", "reading %s", base, file
		if n, ok := in["offset"].(float64); ok {
			op.Detail += fmt.Sprintf(":%.0f", n)
		}
	case "Write":
		op.Kind, op.Verb, op.Text, op.Detail = "edit", "writing %s", base, file+"\n\n"+prefixLines("+ ", in.str("content"))
	case "Edit":
		op.Kind, op.Verb, op.Text = "edit", "editing %s", base
		op.Detail = file + "\n\n" + prefixLines("- ", in.str("old_string")) + "\n" + prefixLines("+ ", in.str("new_string"))
	case "NotebookEdit":
		op.Kind, op.Verb, op.Text, op.Detail = "edit", "editing %s", base, file+"\n\n"+prefixLines("+ ", in.str("new_source"))
	case "Grep", "Glob":
		op.Kind, op.Verb, op.Text = "search", "searching: %s", oneLine(in.str("pattern"))
		op.Detail = in.str("pattern") + "\n" + in.str("path")
	case "Agent", "Task":
		op.Kind = "delegate"
		op.Verb = "assigned → %s"
		op.Text = first(in.str("subagent_type"), "general-purpose") + ": " + oneLine(in.str("description"))
		op.Detail = in.str("prompt")
	case "SendMessage":
		op.Kind, op.Verb, op.Text = "delegate", "message → %s", in.str("to")+": "+oneLine(first(in.str("summary"), in.str("message")))
		op.Detail = in.str("message")
	case "AskUserQuestion":
		op.Kind, op.Verb, op.Detail = "ask", "asking you: %s", pretty(raw)
		if qs, _ := in["questions"].([]any); len(qs) > 0 {
			if q, _ := qs[0].(map[string]any); q != nil {
				op.Text = oneLine(fields(q).str("question"))
			}
		}
	case "SubagentHandback":
		op.Kind, op.Verb, op.Detail = "handback", "delivered the report%s", in.str("message")
	case "WebFetch", "WebSearch":
		op.Kind = "web"
		op.Text = oneLine(first(in.str("query"), in.str("url")))
		op.Detail = op.Text + "\n" + in.str("prompt")
	default:
		op.Text = name
		if strings.HasPrefix(name, "mcp__") {
			parts := strings.SplitN(name, "__", 3)
			op.Text = strings.Join(parts[1:], " › ")
		} else if s := in.str("skill"); s != "" {
			op.Text = "skill: " + s
		}
		op.Detail = pretty(raw)
	}
	return op
}

func pretty(raw json.RawMessage) string {
	var b bytes.Buffer
	if json.Indent(&b, raw, "", "  ") != nil {
		return clean(string(raw))
	}
	return clean(b.String())
}

func prefixLines(p, s string) string {
	if s == "" {
		return ""
	}
	return p + strings.ReplaceAll(s, "\n", "\n"+p)
}

// clean drops escape sequences and control characters: log text must never drive the user's terminal.
func clean(s string) string {
	s = strings.ReplaceAll(ansi.Strip(s), "\t", "    ")
	return strings.Map(func(r rune) rune {
		if r != '\n' && (unicode.IsControl(r) || unicode.Is(unicode.Cf, r)) {
			return -1
		}
		return r
	}, s)
}

func oneLine(s string) string { return limit(strings.Join(strings.Fields(s), " "), 600) }

func limit(s string, n int) string {
	if len(s) <= n {
		return s
	}
	return strings.ToValidUTF8(s[:n], "") + "…"
}
