package main

import (
	"fmt"
	"sort"
	"strings"
	"time"

	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"
	"github.com/charmbracelet/x/ansi"
)

const (
	scanEvery  = time.Second
	frameEvery = 200 * time.Millisecond
)

var (
	cCyan, cPink, cViolet = lipgloss.Color("#22e6ff"), lipgloss.Color("#ff3ea5"), lipgloss.Color("#9d7bff")
	cGreen, cAmber, cRed  = lipgloss.Color("#3dffa2"), lipgloss.Color("#ffc247"), lipgloss.Color("#ff5470")
	cText, cDim, cLine    = lipgloss.Color("#d5e3f5"), lipgloss.Color("#7186a3"), lipgloss.Color("#2b4663")
	cSelect               = lipgloss.Color("#12304a")
)

type pen struct {
	c    lipgloss.Color
	bold bool
}

var pens = map[pen][2]string{} // escape codes around a text; working them out per call dominated drawing

func paint(p pen, s string) string {
	if s == "" {
		return ""
	}
	e, ok := pens[p]
	if !ok {
		pre, post, _ := strings.Cut(lipgloss.NewStyle().Foreground(p.c).Bold(p.bold).Render("x"), "x")
		e = [2]string{pre, post}
		pens[p] = e
	}
	return e[0] + s + e[1]
}

func fg(c lipgloss.Color, s string) string   { return paint(pen{c, false}, s) }
func bold(c lipgloss.Color, s string) string { return paint(pen{c, true}, s) }

var stateName = map[State]string{Offline: "CLOSED", Finished: "DONE", Ready: "READY", Stalled: "SILENT",
	Thinking: "THINKING", Running: "WORKING", Delegating: "AWAITING TEAM", Waiting: "NEEDS YOU"}
var stateColor = map[State]lipgloss.Color{Offline: cDim, Finished: cDim, Ready: cText, Stalled: cRed,
	Thinking: cViolet, Running: cGreen, Delegating: cCyan, Waiting: cAmber}
var stateGlyph = map[State]string{Offline: "○", Finished: "✓", Ready: "◇", Stalled: "!", Delegating: "◈", Waiting: "◆"}

var kindGlyph = map[string]string{"shell": "❯", "test": "⚗", "read": "◉", "edit": "✎", "search": "⌕", "web": "◎",
	"delegate": "⇢", "ask": "?", "tool": "◆", "say": "»", "user": "◀", "handback": "✓"}
var kindColor = map[string]lipgloss.Color{"shell": cGreen, "test": cAmber, "read": cCyan, "edit": cPink, "search": cCyan,
	"web": cCyan, "delegate": cViolet, "ask": cAmber, "tool": cViolet, "say": cText, "user": cAmber, "handback": cGreen}

var tabs = []string{"LIVE", "COMMANDS", "TASK", "FILES"}
var modes = []string{"OPEN SESSIONS", "ACTIVE ONLY", "ALL"}

type (
	snapMsg  Snapshot
	scanMsg  struct{}
	frameMsg struct{}
)

type UI struct {
	store     *Store
	snap      Snapshot
	ready     bool
	w, h      int
	frame     int
	sel       string // key of the selected agent
	top       int    // first agent row shown
	mode, tab int
	right     bool // focus is on the detail panel
	cursor    int  // selected op in CANLI/KOMUTLAR
	follow    bool // keep the cursor on the newest op
	scroll    int  // TASK/FILES and the op viewer
	viewing   *Op
	viewAgent string
	typing    bool
	filter    string
	help      bool
	hidden    map[string]bool
	grid      bool // the workspace view
	onLinks   bool // its focus is on the exchange list
	link      int  // selected link
}

func newUI(s *Store) *UI { return &UI{store: s, follow: true, hidden: loadHidden(s.home)} }

func (u *UI) scan() tea.Msg { return snapMsg(u.store.Scan()) }

func frame() tea.Cmd { return tea.Tick(frameEvery, func(time.Time) tea.Msg { return frameMsg{} }) }

func (u *UI) Init() tea.Cmd { return tea.Batch(u.scan, frame()) }

func (u *UI) Update(msg tea.Msg) (tea.Model, tea.Cmd) {
	switch m := msg.(type) {
	case tea.WindowSizeMsg:
		u.w, u.h = m.Width, m.Height
	case frameMsg:
		u.frame++
		return u, frame()
	case scanMsg:
		return u, u.scan
	case snapMsg: // the next scan starts only after this one, so the store is never used twice at once
		before := u.opID()
		u.snap, u.ready = u.shown(Snapshot(m)), true
		u.keepOp(before)
		if !u.onLinks {
			u.link = len(u.snap.Links) - 1
		}
		u.link = max(0, min(u.link, len(u.snap.Links)-1))
		u.refreshViewed()
		return u, tea.Tick(scanEvery, func(time.Time) tea.Msg { return scanMsg{} })
	case tea.KeyMsg:
		return u.key(m)
	}
	return u, nil
}

func opKey(o Op) string { return o.ID + "|" + o.T.String() + "|" + o.Kind }

func (u *UI) opID() string {
	if ops := u.listed(); u.cursor < len(ops) {
		return opKey(ops[u.cursor])
	}
	return ""
}

// keepOp keeps the same op selected when new ones arrive or old ones drop off.
func (u *UI) keepOp(id string) {
	ops := u.listed()
	if !u.follow {
		for i, o := range ops {
			if opKey(o) == id {
				u.cursor = i
				return
			}
		}
	}
	if u.follow {
		u.cursor = len(ops) - 1
	}
	u.cursor = max(0, min(u.cursor, len(ops)-1))
}

func (u *UI) refreshViewed() {
	if u.viewing == nil {
		return
	}
	for _, a := range u.snap.Agents {
		if a.Key == u.viewAgent {
			for i := range a.Ops {
				if opKey(a.Ops[i]) == opKey(*u.viewing) {
					u.viewing = &a.Ops[i]
				}
			}
		}
	}
}

func (u *UI) key(m tea.KeyMsg) (tea.Model, tea.Cmd) {
	k := m.String()
	if k == "ctrl+c" {
		return u, tea.Quit
	}
	if u.typing {
		switch k {
		case "enter":
			u.typing = false
		case "esc":
			u.typing, u.filter = false, ""
		case "backspace":
			if r := []rune(u.filter); len(r) > 0 {
				u.filter = string(r[:len(r)-1])
			}
		default:
			if m.Type == tea.KeyRunes || m.Type == tea.KeySpace {
				u.filter += string(m.Runes)
			}
		}
		return u, nil
	}
	if k == "t" {
		toggleLang(u.store.home)
		return u, nil
	}
	if u.help {
		u.help = false
		return u, nil
	}
	if u.viewing != nil {
		switch k {
		case "esc", "q", "enter", "left", "h":
			u.viewing, u.scroll = nil, 0
		default:
			u.scrollBy(k)
		}
		return u, nil
	}
	switch k {
	case "x":
		if u.grid && u.onLinks {
			if u.link < len(u.snap.Links) {
				u.hide(u.snap.Links[u.link].id())
			}
		} else if a := u.selected(); a != nil {
			u.hide(a.Root)
		}
		return u, nil
	case "X":
		u.unhideAll()
		return u, nil
	}
	if u.grid && u.gridKey(k) {
		return u, nil
	}
	switch k {
	case "o":
		u.grid, u.onLinks = true, false
		u.store.deep.Store(true)
	case "q":
		return u, tea.Quit
	case "?":
		u.help = true
	case "/":
		u.typing, u.filter = true, ""
	case "a":
		u.mode = (u.mode + 1) % len(modes)
	case "1", "2", "3", "4":
		u.setTab(int(k[0] - '1'))
	case "tab":
		u.setTab((u.tab + 1) % len(tabs))
	case "shift+tab":
		u.setTab((u.tab + len(tabs) - 1) % len(tabs))
	case "f":
		u.follow = true
		u.keepOp("")
	case "esc":
		if u.right {
			u.right = false
		} else {
			u.filter = ""
		}
	case "left", "h":
		u.right = false
	case "right", "l":
		u.right = true
	case "enter":
		if !u.right {
			u.right = true
		} else if ops := u.listed(); u.tab < 2 && u.cursor < len(ops) {
			o := ops[u.cursor]
			u.viewing, u.viewAgent, u.scroll = &o, u.sel, 0
		}
	default:
		if !u.right {
			u.moveAgent(k)
		} else if u.tab < 2 {
			n := len(u.listed())
			u.cursor = max(0, min(step(k, u.cursor, n, 10), n-1))
			u.follow = u.cursor >= n-1
		} else {
			u.scrollBy(k)
		}
	}
	return u, nil
}

func step(k string, at, n, page int) int {
	switch k {
	case "up", "k":
		return at - 1
	case "down", "j":
		return at + 1
	case "pgup", "ctrl+u":
		return at - page
	case "pgdown", "ctrl+d", " ":
		return at + page
	case "g", "home":
		return 0
	case "G", "end":
		return n - 1
	}
	return at
}

func (u *UI) scrollBy(k string) { u.scroll = max(0, step(k, u.scroll, 1<<20, 12)) }

func (u *UI) setTab(i int) {
	u.tab, u.scroll, u.follow = i, 0, true
	u.keepOp("")
}

func (u *UI) moveAgent(k string) {
	as := u.visible()
	if len(as) == 0 {
		return
	}
	i := max(0, min(step(k, u.index(as), len(as), 6), len(as)-1))
	if as[i].Key != u.sel {
		u.sel, u.scroll, u.follow = as[i].Key, 0, true
		u.keepOp("")
	}
}

func (u *UI) index(as []*Agent) int {
	for i, a := range as {
		if a.Key == u.sel {
			return i
		}
	}
	return 0
}

func (u *UI) visible() []*Agent {
	var out []*Agent
	q := strings.ToLower(u.filter)
	open := false
	for _, a := range u.snap.Agents {
		if a.Depth == 0 {
			open = a.State != Offline
		}
		if (u.mode == 0 && !open) || (u.mode == 1 && !a.State.Active()) {
			continue
		}
		if q != "" && !strings.Contains(strings.ToLower(a.Name+" "+a.Type+" "+a.Team+" "+a.Title+" "+a.Now), q) {
			continue
		}
		out = append(out, a)
	}
	return out
}

func (u *UI) selected() *Agent {
	as := u.visible()
	if len(as) == 0 {
		return nil
	}
	a := as[u.index(as)]
	u.sel = a.Key
	return a
}

// listed is the op list behind the current tab.
func (u *UI) listed() []Op {
	a := u.selected()
	if a == nil || u.tab > 1 {
		return nil
	}
	if u.tab == 0 {
		return a.Ops
	}
	var out []Op
	for _, o := range a.Ops {
		if o.Kind == "shell" || o.Kind == "test" {
			out = append(out, o)
		}
	}
	return out
}

// ---- drawing ----

func fit(s string, w int) string {
	if w <= 0 {
		return ""
	}
	s = ansi.Truncate(s, w, "…")
	return s + strings.Repeat(" ", max(0, w-ansi.StringWidth(s)))
}

func spread(l, r string, w int) string {
	rw := ansi.StringWidth(r)
	if rw >= w {
		return fit(l, w)
	}
	return fit(l, w-rw) + r
}

func wrap(s string, w int) []string { return strings.Split(ansi.Wrap(s, max(w, 8), "/&|;,"), "\n") }

// panel draws a w×h frame around lines, with a title on the border.
func panel(title, note string, lines []string, w, h int, focus bool) []string {
	c := cLine
	if focus {
		c = cCyan
	}
	in := w - 4
	head := fg(c, "╭─") + bold(cCyan, "⟨ "+title+" ⟩")
	if note != "" {
		note = " " + note + " "
	}
	fill := w - ansi.StringWidth(head) - ansi.StringWidth(note) - 2
	if fill < 0 {
		note, fill = "", max(0, w-ansi.StringWidth(head)-2)
	}
	out := []string{fit(head+fg(c, strings.Repeat("─", fill))+fg(cDim, note)+fg(c, "─╮"), w)}
	for i := 0; i < h-2; i++ {
		l := ""
		if i < len(lines) {
			l = lines[i]
		}
		out = append(out, fg(c, "│ ")+fit(l, in)+fg(c, " │"))
	}
	return append(out, fg(c, "╰"+strings.Repeat("─", max(0, w-2))+"╯"))
}

var spin = []string{"⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"}
var pulse = []string{"·", "∙", "●", "∙"}

func (u *UI) glyph(s State) string {
	switch s {
	case Running:
		return spin[u.frame%len(spin)]
	case Thinking:
		return pulse[u.frame/2%len(pulse)]
	}
	return stateGlyph[s]
}

func (u *UI) View() string {
	if u.w == 0 {
		return ""
	}
	if u.w < 70 || u.h < 18 {
		return T("Terminal too small: at least 70×18 is needed.")
	}
	out := u.header()
	body := u.h - len(out) - 1
	switch {
	case !u.ready:
		out = append(out, panel(T("LINK"), "", []string{"", fg(cCyan, spin[u.frame%len(spin)]+T(" scanning for agent signals…"))}, u.w, body, true)...)
	case u.help:
		out = append(out, panel(T("HELP"), T("press any key to close"), helpText(), u.w, body, true)...)
	case u.viewing != nil:
		out = append(out, u.viewer(body)...)
	case u.grid:
		out = append(out, u.gridView(body)...)
	default:
		feed := 0
		if u.h >= 32 {
			feed = 8
		}
		lw := max(34, min(u.w*36/100, 62))
		left, right := u.agentList(lw, body-feed), u.detail(u.w-lw, body-feed)
		for i := range left {
			out = append(out, left[i]+right[i])
		}
		if feed > 0 {
			out = append(out, u.feed(u.w, feed)...)
		}
	}
	return strings.Join(append(out, u.footer()), "\n")
}

var helpLines = []string{"",
	"↑ ↓ / j k      select an agent or a row", "→ / Enter      go to the details; Enter again opens the full command and its output",
	"← / Esc        go back", "1 2 3 4 / Tab  LIVE · COMMANDS · TASK · FILES",
	"o              WORKSPACE: desks, data exchange, memory and hardware (Tab: exchange list)",
	"a              open sessions → active only → all", "/              search the agents (Esc clears)",
	"x / X          hide the selected session or hand-over (logs are kept) / show everything again", "t              English / Türkçe", "f              jump to the newest step and follow", "PgUp PgDn g G  scroll fast", "q              quit", "",
	"Tokens and cost are estimates based on aiset's price table."}

func (u *UI) header() []string {
	active, waiting, cmds, tokens, money := 0, 0, 0, 0, 0.0
	buckets := make([]int, 30)
	for _, a := range u.snap.Agents {
		if a.State.Active() {
			active++
		}
		if a.State == Waiting {
			waiting++
		}
		tokens += a.Tokens
		money += a.Cost
		for _, o := range a.Ops {
			if !o.Done && a.State == Running && (o.Kind == "shell" || o.Kind == "test") {
				cmds++
			}
			if i := int(u.snap.At.Sub(o.T) / time.Minute); i >= 0 && i < len(buckets) {
				buckets[len(buckets)-1-i]++
			}
		}
	}
	logo := bold(cPink, "◢◤ ") + bold(cCyan, "A I S E T") + fg(cDim, " // ") + bold(cViolet, "F L O O R")
	scan := []rune("▱▱▱▱▱▱▱▱")
	scan[u.frame/2%len(scan)] = '▰'
	line1 := spread(" "+logo, fg(cCyan, string(scan))+"  "+bold(cText, time.Now().Format("15:04:05"))+" ", u.w)
	wait := fg(cDim, T("0 waiting for you"))
	if waiting > 0 {
		wait = bold(cAmber, fmt.Sprintf(T("◆ %d WAITING FOR YOU"), waiting))
	}
	sep := fg(cLine, "  ┃  ")
	stats := " " + bold(cGreen, fmt.Sprintf(T("● %d active"), active)) + sep + wait + sep + fg(cText, fmt.Sprintf(T("❯ commands running: %d"), cmds)) +
		sep + fg(cText, human(tokens)+T(" tokens")) + sep + fg(cText, fmt.Sprintf("≈ $%.2f", money))
	chart := fg(cDim, T("  30 min ")) + fg(cPink, spark(buckets)) + " "
	if ansi.StringWidth(stats)+ansi.StringWidth(chart) > u.w {
		chart = "" // the numbers matter more
	}
	return []string{line1, spread(stats, chart, u.w)}
}

func spark(v []int) string {
	top := 1
	for _, n := range v {
		top = max(top, n)
	}
	bars := []rune("▁▂▃▄▅▆▇█")
	var b strings.Builder
	for _, n := range v {
		b.WriteRune(bars[n*(len(bars)-1)/top])
	}
	return b.String()
}

func nameColor(a *Agent) lipgloss.Color {
	if len(a.Color) == 7 && a.Color[0] == '#' {
		return lipgloss.Color(a.Color)
	}
	return cText
}

func (u *UI) agentList(w, h int) []string {
	as := u.visible()
	sel := u.selected()
	in, rows := w-4, (h-2)/2
	at := u.index(as)
	u.top = max(0, min(u.top, len(as)-rows))
	if at < u.top {
		u.top = at
	} else if at >= u.top+rows {
		u.top = at - rows + 1
	}
	var lines []string
	for i := u.top; i < len(as) && i < u.top+rows; i++ {
		a := as[i]
		pad := strings.Repeat("  ", min(a.Depth, 4))
		c := stateColor[a.State]
		team := ""
		if a.Depth == 0 {
			team = fg(cDim, " "+a.Team)
		}
		edge := " "
		if a == sel {
			edge = bold(cPink, "▌")
		}
		age := ""
		if a.State.Active() {
			age = fg(c, clock(time.Since(a.Since)))
		} else if !a.Last.IsZero() {
			age = fg(cDim, a.Last.Local().Format("15:04"))
		}
		now := a.Now
		if !a.State.Active() {
			now = a.Title
		}
		l1 := edge + pad + bold(c, u.glyph(a.State)) + " " + bold(nameColor(a), a.Name) + team
		l2 := edge + pad + "  " + fg(cDim, now)
		if a.State.Active() {
			l2 = edge + pad + "  " + fg(cText, now)
		}
		l1, l2 = spread(l1, " "+age, in), fit(l2, in)
		if a == sel {
			l1, l2 = tint(l1), tint(l2)
		}
		lines = append(lines, l1, l2)
	}
	if len(as) == 0 {
		lines = []string{"", fg(cDim, T("No agents in this view.")), fg(cDim, T("a: change the view"))}
	}
	note := fmt.Sprintf("%s %d", T(modes[u.mode]), len(as))
	if u.filter != "" {
		note = "/" + u.filter + " " + fmt.Sprint(len(as))
	}
	return panel(T("AGENTS"), note, lines, w, h, !u.right)
}

// tint puts the selection background behind an already coloured line.
func tint(s string) string {
	bg := lipgloss.NewStyle().Background(cSelect).Render(" ")
	i := strings.IndexByte(bg, ' ')
	if i <= 0 {
		return s
	}
	on := bg[:i]
	return on + strings.ReplaceAll(strings.ReplaceAll(s, "\x1b[0m", "\x1b[0m"+on), "\x1b[m", "\x1b[m"+on) + "\x1b[0m"
}

func (u *UI) detail(w, h int) []string {
	a := u.selected()
	if a == nil {
		return panel(T("DETAILS"), "", nil, w, h, u.right)
	}
	in := w - 4
	var bar []string
	for i, t := range tabs {
		label := fmt.Sprintf(" %d %s ", i+1, T(t))
		if i == u.tab {
			bar = append(bar, lipgloss.NewStyle().Bold(true).Foreground(lipgloss.Color("#04121c")).Background(cCyan).Render(label))
		} else {
			bar = append(bar, fg(cDim, label))
		}
	}
	lines := []string{strings.Join(bar, " "), ""}
	room := h - 2 - len(lines)
	switch u.tab {
	case 0:
		top := u.live(a, in, room)
		lines = append(lines, top...)
		lines = append(lines, u.opList(in, room-len(top))...)
	case 1:
		if len(u.listed()) == 0 {
			lines = append(lines, fg(cDim, T("This agent hasn't run a command yet.")))
		} else {
			lines = append(lines, u.opList(in, room)...)
		}
	case 2:
		lines = append(lines, u.scrolled(u.mission(a, in), room)...)
	case 3:
		lines = append(lines, u.scrolled(fileLines(a, in), room)...)
	}
	return panel(a.Name, first(a.Role, a.Type), lines, w, h, u.right)
}

func (u *UI) scrolled(l []string, room int) []string {
	u.scroll = max(0, min(u.scroll, len(l)-room))
	return l[u.scroll:min(len(l), u.scroll+max(room, 0))]
}

func (u *UI) live(a *Agent, w, room int) []string {
	c := stateColor[a.State]
	row := func(k, v string) string { return fg(cDim, fit(k, 9)) + v }
	status := bold(c, u.glyph(a.State)+" "+T(stateName[a.State]))
	if a.State.Active() {
		status += fg(c, "  "+clock(time.Since(a.Since)))
	}
	out := []string{spread(row(T("STATUS"), status), fg(cDim, model(a.Model)), w), row(T("TASK"), fg(cText, a.Title))}
	if a.AssignedBy != "" {
		out = append(out, row(T("FROM"), fg(cViolet, a.AssignedBy)))
	}
	where := a.Cwd
	if a.Branch != "" {
		where += "  ⎇ " + a.Branch
	}
	out = append(out, row(T("WHERE"), fg(cDim, where)),
		row(T("LOAD"), fg(cText, fmt.Sprintf(T("%s tokens · context %s · %d steps · ≈ $%.2f"), human(a.Tokens), human(a.Ctx), a.ToolCount, a.Cost))), "")

	if op := current(a); op != nil && a.State.Active() {
		out = append(out, rule(T("NOW"), w))
		body := wrap(op.Detail, w-2)
		keep := max(2, min(7, room-len(out)-7))
		for i, l := range body {
			if i == keep {
				out = append(out, fg(cDim, fmt.Sprintf(T("  … %d more lines (open with Enter)"), len(body)-keep)))
				break
			}
			out = append(out, fg(kindColor[op.Kind], "┃ ")+fg(cText, l))
		}
		out = append(out, "")
	}
	if len(a.Procs) > 0 && room-len(out) > 8 {
		out = append(out, rule(T("SYSTEM PROCESSES"), w))
		for i, p := range a.Procs {
			if i == 4 {
				out = append(out, fg(cDim, fmt.Sprintf(T("  … %d more processes"), len(a.Procs)-i)))
				break
			}
			out = append(out, spread(fg(cPink, fmt.Sprintf("%7d ", p.PID))+fg(cText, p.Cmd), fg(cDim, fmt.Sprintf(" %s %s %s", pct(p.CPU), bytesOf(p.RSS), clock(p.Age))), w))
		}
		out = append(out, "")
	}
	return append(out, rule(T("STREAM"), w))
}

func current(a *Agent) *Op {
	for i := len(a.Ops) - 1; i >= 0; i-- {
		if !a.Ops[i].Done {
			return &a.Ops[i]
		}
	}
	return nil
}

func rule(t string, w int) string {
	return bold(cPink, "▪ "+t+" ") + fg(cLine, strings.Repeat("─", max(0, w-ansi.StringWidth(t)-3)))
}

func (u *UI) opList(w, room int) []string {
	ops := u.listed()
	if room <= 0 {
		return nil
	}
	start := max(0, min(u.cursor-room/2, len(ops)-room))
	var out []string
	for i := start; i < len(ops) && len(out) < room; i++ {
		l := u.opRow(ops[i], w, u.selected().State)
		if u.right && i == u.cursor {
			l = tint(l)
		}
		out = append(out, l)
	}
	return out
}

func (u *UI) opRow(o Op, w int, s State) string {
	mark := ""
	switch {
	case !o.IsTool():
	case !o.Done && s.Active():
		mark = fg(cGreen, spin[u.frame%len(spin)]+" "+clock(time.Since(o.T)))
	case !o.Done:
		mark = fg(cDim, T("cut short"))
	case o.Err:
		mark = fg(cRed, "✗ "+short(o.Duration(o.End)))
	case o.Bg:
		mark = fg(cViolet, T("background"))
	default:
		mark = fg(cDim, "✓ "+short(o.Duration(o.End)))
	}
	text := cText
	if o.Kind == "say" {
		text = cDim
	}
	return spread(fg(cDim, o.T.Local().Format("15:04:05 "))+bold(kindColor[o.Kind], kindGlyph[o.Kind])+" "+fg(text, o.Line()), " "+mark, w)
}

func (u *UI) mission(a *Agent, w int) []string {
	title := T("LATEST INSTRUCTION")
	if a.Sub {
		title = T("ASSIGNED TASK · ") + a.AssignedBy
	}
	out := []string{rule(title, w)}
	out = append(out, colored(first(a.Prompt, "—"), w, cText)...)
	var given []string
	for _, o := range a.Ops {
		if o.Kind == "delegate" {
			given = append(given, u.opRow(o, w, a.State))
		}
	}
	if len(given) > 0 {
		out = append(append(out, "", rule(T("WORK HANDED OUT"), w)), given...)
	}
	if a.Report != "" {
		title = T("LATEST MESSAGE")
		if a.State == Finished {
			title = T("REPORT")
		}
		out = append(append(out, "", rule(title, w)), colored(a.Report, w, cText)...)
	}
	return out
}

func colored(s string, w int, c lipgloss.Color) []string {
	out := wrap(s, w)
	for i := range out {
		out[i] = fg(c, out[i])
	}
	return out
}

func fileLines(a *Agent, w int) []string {
	if len(a.Files) == 0 {
		return []string{fg(cDim, T("No files touched with Read/Edit/Write."))}
	}
	var out []string
	for _, f := range a.Files {
		p := f.Path
		if a.Cwd != "" {
			p, _ = within(p, a.Cwd)
		}
		n := fg(cCyan, fmt.Sprintf(" ◉ %-3d", f.Reads))
		if f.Edits > 0 {
			n += fg(cPink, fmt.Sprintf(" ✎ %-3d", f.Edits))
		} else {
			n += "      "
		}
		if over := ansi.StringWidth(p) + 9 + ansi.StringWidth(n) - w; over > 0 {
			p = ansi.TruncateLeft(p, over+1, "…") // keep the file name visible
		}
		out = append(out, spread(fg(cDim, f.Last.Local().Format("15:04:05 "))+fg(cText, p), n, w))
	}
	return out
}

func (u *UI) feed(w, h int) []string {
	type item struct {
		a *Agent
		o Op
	}
	var all []item
	for _, a := range u.snap.Agents {
		for i := max(0, len(a.Ops)-h); i < len(a.Ops); i++ {
			all = append(all, item{a, a.Ops[i]})
		}
	}
	sort.SliceStable(all, func(i, j int) bool { return all[i].o.T.Before(all[j].o.T) })
	all = all[max(0, len(all)-(h-2)):]
	var lines []string
	for _, it := range all {
		who := fit(it.a.Name, 14)
		lines = append(lines, bold(nameColor(it.a), who)+" "+u.opRow(it.o, w-4-15, it.a.State))
	}
	return panel(T("GLOBAL STREAM"), T("all agents"), lines, w, h, false)
}

func (u *UI) viewer(h int) []string {
	o, in := *u.viewing, u.w-4
	lines := []string{rule(T("INPUT"), in)}
	for _, l := range wrap(o.Detail, in) {
		c := cText
		if o.Kind == "edit" && strings.HasPrefix(l, "+ ") {
			c = cGreen
		} else if o.Kind == "edit" && strings.HasPrefix(l, "- ") {
			c = cRed
		} else if strings.HasPrefix(l, "# ") {
			c = cDim
		}
		lines = append(lines, fg(c, l))
	}
	if o.IsTool() {
		title, c := T("OUTPUT"), cText
		if o.Err {
			title, c = T("ERROR"), cRed
		}
		lines = append(lines, "", rule(title, in))
		switch {
		case !o.Done:
			lines = append(lines, fg(cDim, T("No result yet; output appears when the command ends.")))
		case o.Output == "":
			lines = append(lines, fg(cDim, T("(empty)")))
		default:
			lines = append(lines, colored(o.Output, in, c)...)
		}
	}
	total := len(lines)
	lines = u.scrolled(lines, h-2)
	name := first(o.Tool, T("MESSAGE"))
	note := fmt.Sprintf("%s · %d-%d/%d", o.T.Local().Format("15:04:05"), u.scroll+1, u.scroll+len(lines), total)
	return panel(name, note, lines, u.w, h, true)
}

func (u *UI) footer() string {
	if u.typing {
		return fit(bold(cPink, T(" SEARCH ❯ "))+fg(cText, u.filter)+fg(cCyan, "█"), u.w)
	}
	keys := []string{"↑↓", "select", "→", "details", "Enter", "open", "1-4", "tab", "a", "view", "o", "workspace", "/", "search", "f", "follow", "?", "help", "t", "Türkçe", "q", "quit"}
	if u.grid {
		keys = []string{"↑↓", "select desk", "Enter", "open agent", "Tab", "data exchange", "a", "view", "/", "search", "o", "back to list", "t", "Türkçe", "q", "quit"}
		if u.onLinks {
			keys = []string{"↑↓", "select hand-over", "Enter", "open content", "Tab", "desks", "x", "hide", "o", "back to list", "t", "Türkçe", "q", "quit"}
		}
	}
	if u.viewing != nil {
		keys = []string{"↑↓ PgUp PgDn", "scroll", "Esc", "back"}
	}
	var b strings.Builder
	for i := 0; i < len(keys); i += 2 {
		b.WriteString(" " + bold(cCyan, keys[i]) + " " + fg(cDim, T(keys[i+1])) + " ")
	}
	return fit(b.String(), u.w)
}

func model(m string) string { return strings.TrimPrefix(m, "claude-") }

func human(n int) string {
	switch {
	case n >= 1e6:
		return fmt.Sprintf("%.1fM", float64(n)/1e6)
	case n >= 1e3:
		return fmt.Sprintf("%.1fk", float64(n)/1e3)
	}
	return fmt.Sprint(n)
}

func clock(d time.Duration) string {
	s := int(max(d, 0).Seconds())
	if s >= 3600 {
		return fmt.Sprintf("%d:%02d:%02d", s/3600, s/60%60, s%60)
	}
	return fmt.Sprintf("%02d:%02d", s/60, s%60)
}

func short(d time.Duration) string {
	if d < 10*time.Second {
		return fmt.Sprintf("%.1fs", max(d, 0).Seconds())
	}
	return clock(d)
}
