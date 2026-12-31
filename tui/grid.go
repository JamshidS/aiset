package main

import (
	"fmt"
	"sort"
	"strings"
	"time"

	"github.com/charmbracelet/lipgloss"
	"github.com/charmbracelet/x/ansi"
)

// The workspace view: a desk per agent, the hand-overs between them, and the machine they run on.
// Everything drawn is measured; movement on a wire means that agent is working or something was just handed over.

const (
	deskRows = 9 // height of one desk
	fresh    = 25 * time.Second
)

var linkColor = map[string]lipgloss.Color{"TASK": cViolet, "MESSAGE": cAmber, "REPORT": cGreen, "FILE": cCyan}

// gridKey handles a key in the workspace view; false passes it on to the common keys.
func (u *UI) gridKey(k string) bool {
	switch k {
	case "o", "esc":
		if k == "esc" && u.filter != "" {
			u.filter = ""
			return true
		}
		u.grid = false
		u.store.deep.Store(false)
	case "tab", "shift+tab":
		u.onLinks = !u.onLinks
	case "enter":
		if !u.onLinks {
			u.grid, u.right = false, true
			u.store.deep.Store(false)
			u.setTab(0)
		} else if u.link < len(u.snap.Links) {
			l := u.snap.Links[u.link]
			u.viewing, u.viewAgent, u.scroll = &l.Op, l.Owner, 0
		}
	case "q", "?", "/", "a":
		return false
	case "left", "h":
		u.moveAgent("up")
	case "right", "l":
		u.moveAgent("down")
	default:
		if u.onLinks {
			u.link = max(0, min(step(k, u.link, len(u.snap.Links), 6), len(u.snap.Links)-1))
		} else {
			u.moveAgent(k)
		}
	}
	return true
}

func (u *UI) gridView(h int) []string {
	low := max(6, min(12, h/4))
	hw := 0
	if u.w >= 100 {
		hw = max(40, min(56, u.w*32/100))
	}
	out := u.floor(u.w-hw, h-low)
	if hw > 0 {
		for i, l := range u.machine(hw, h-low) {
			out[i] += l
		}
	}
	return append(out, u.exchange(u.w, low)...)
}

// ---- a line of single cells, for wires and borders with something moving on them ----

type cell struct {
	r rune
	c lipgloss.Color
}

type cells []cell

func newCells(n int) cells {
	c := make(cells, max(n, 0))
	for i := range c {
		c[i] = cell{' ', cLine}
	}
	return c
}

func (c cells) set(i int, r rune, col lipgloss.Color) {
	if i >= 0 && i < len(c) {
		c[i] = cell{r, col}
	}
}

func (c cells) String() string {
	var b strings.Builder
	for i := 0; i < len(c); {
		j := i
		var run []rune
		for ; j < len(c) && c[j].c == c[i].c; j++ {
			run = append(run, c[j].r)
		}
		b.WriteString(fg(c[i].c, string(run)))
		i = j
	}
	return b.String()
}

// ---- desks ----

func (u *UI) floor(w, h int) []string {
	as, sel := u.visible(), u.selected()
	in, room := w-4, h-2
	var lines []string
	from, to := 0, 0 // rows of the selected desk
	last := map[string]Link{}
	for _, l := range u.snap.Links {
		for _, k := range []string{l.FromKey, l.ToKey} {
			if k != "" {
				last[k] = l
			}
		}
	}
	count := map[string]map[string]int{}
	for _, l := range u.snap.Links {
		for k, dir := range map[string]string{l.FromKey: "⇡", l.ToKey: "⇣"} {
			if k != "" {
				if count[k] == nil {
					count[k] = map[string]int{}
				}
				count[k][dir]++
			}
		}
	}
	for i := 0; i < len(as); {
		j := i + 1
		for j < len(as) && as[j].Root == as[i].Root {
			j++
		}
		group := as[i:j]
		i = j
		kids := group
		if group[0].Depth == 0 {
			if group[0] == sel {
				from, to = len(lines), len(lines)+deskRows
			}
			kids = group[1:]
			lines = append(lines, u.desk(group[0], in, group[0] == sel, len(kids) > 0, count[group[0].Key])...)
		}
		cols := max(1, min((in-2)/40, max(len(kids), 1)))
		cw := (in - 2 - (cols - 1)) / cols
		for r := 0; r < len(kids); r += cols {
			row := kids[r:min(len(kids), r+cols)]
			more := r+cols < len(kids)
			lines = append(lines, u.wire(row, in, cw, more, last))
			at := len(lines)
			for k := 0; k < deskRows; k++ {
				g := "  "
				if more {
					g = fg(cLine, " │")
				}
				lines = append(lines, g)
			}
			for n, a := range row {
				if a == sel {
					from, to = at-1, at+deskRows
				}
				for k, l := range u.desk(a, cw, a == sel, false, count[a.Key]) {
					if n > 0 {
						l = " " + l
					}
					lines[at+k] += l
				}
			}
		}
		lines = append(lines, "")
	}
	if len(as) == 0 {
		lines = []string{"", fg(cDim, T("Nobody is at a desk right now.")), fg(cDim, T("a: change the view"))}
	}
	// keep the selected desk on screen, without moving when everything fits
	top := max(0, min(u.top, len(lines)-room))
	if to > top+room {
		top = to - room
	}
	if from < top {
		top = from
	}
	u.top = top
	note := fmt.Sprintf(T("%s · desks: %d"), T(modes[u.mode]), len(as))
	if below := len(lines) - 1 - top - room; below > 0 {
		note += T(" · ↓ more")
	}
	return panel(T("WORKSPACE"), note, lines[min(top, len(lines)):], w, h, !u.onLinks)
}

// wire draws the bus from the lead to one row of desks.
func (u *UI) wire(row []*Agent, w, cw int, more bool, last map[string]Link) string {
	c := newCells(w)
	center := func(i int) int { return 2 + i*(cw+1) + cw/2 }
	end := center(len(row) - 1)
	for x := 2; x < end; x++ {
		c.set(x, '─', cLine)
	}
	c.set(1, '╰', cLine)
	if more {
		c.set(1, '├', cLine)
	}
	for i, a := range row {
		r := '┬'
		if i == len(row)-1 {
			r = '╮'
		}
		col := cLine
		if a.State.Active() {
			col = stateColor[a.State]
		}
		c.set(center(i), r, col)
	}
	for i, a := range row {
		span := center(i) - 1
		l, ok := last[a.Key]
		switch {
		case ok && time.Since(l.T) < fresh: // just handed over: a train of packets in its direction
			for n := 0; n < span; n += 7 {
				x := (n + u.frame*2) % span
				if l.FromKey == a.Key {
					x = span - 1 - x
					c.set(1+x, '◂', linkColor[l.Kind])
				} else {
					c.set(1+x, '▸', linkColor[l.Kind])
				}
			}
		case a.State.Active():
			c.set(1+u.frame%span, '•', nameColor(a))
		}
	}
	return c.String()
}

func (u *UI) desk(a *Agent, w int, sel, trunk bool, count map[string]int) []string {
	edge := cLine
	if a.State.Active() {
		edge = nameColor(a)
	}
	if sel {
		edge = cPink
	}
	tl, tr, bl, br, hz, vt := '╭', '╮', '╰', '╯', '─', "│"
	if sel {
		tl, tr, bl, br, hz, vt = '┏', '┓', '┗', '┛', '━', "┃"
	}
	in := w - 4
	c := stateColor[a.State]

	// top border: a light runs along it while the agent works
	name := " " + a.Name + " "
	bar := newCells(max(0, w-ansi.StringWidth(name)-4))
	for i := range bar {
		bar.set(i, hz, edge)
	}
	if a.State.Active() && len(bar) > 0 {
		x := u.frame % len(bar)
		bar.set(x, hz, cText)
		bar.set(x-1, hz, cCyan)
	}
	out := []string{fit(fg(edge, string(tl)+string(hz))+bold(nameColor(a), name)+bar.String()+fg(edge, string(hz)+string(tr)), w)}
	put := func(l string) { out = append(out, fg(edge, vt+" ")+fit(l, in)+fg(edge, " "+vt)) }

	age := ""
	if a.State.Active() {
		age = clock(time.Since(a.Since))
	} else if !a.Last.IsZero() {
		age = a.Last.Local().Format("15:04")
	}
	tag := first(a.Role, a.Type)
	if a.Depth == 0 {
		tag = a.Team
	} else if a.Depth > 1 {
		tag = "↳ " + a.AssignedBy
	}
	put(spread(bold(c, u.glyph(a.State)+" "+T(stateName[a.State]))+fg(cDim, "  "+tag), fg(c, " "+age), in))

	// the monitor
	screen := []string{fg(cDim, "▐ ") + fg(cDim, a.Title), fg(cDim, "▐ ") + fg(cText, a.Now)}
	if op := current(a); op != nil && a.State.Active() && op.Kind != "delegate" {
		screen[1] = fg(cDim, "▐ ") + bold(kindColor[op.Kind], kindGlyph[op.Kind]) + " " + fg(cText, op.Line())
	}
	put(screen[0])
	put(screen[1])

	for _, l := range memoryLines(a, in) {
		put(l)
	}
	put(spread(fg(cGreen, fmt.Sprintf(T("⇣ %d received"), count["⇣"]))+"  "+fg(cViolet, fmt.Sprintf(T("⇡ %d sent"), count["⇡"])),
		fg(cDim, fmt.Sprintf(" %s tok · ≈ $%.2f", human(a.Tokens), a.Cost)), in))

	foot := newCells(w)
	for i := range foot {
		foot.set(i, hz, edge)
	}
	foot.set(0, bl, edge)
	foot.set(w-1, br, edge)
	if trunk {
		foot.set(1, '┬', edge)
	}
	return append(out, foot.String())
}

// memoryLines is three rows: the process at this desk, then its two largest writable memory areas.
func memoryLines(a *Agent, w int) []string {
	p, shared := a.Host, a.Sub
	if len(a.Procs) > 0 {
		p, shared = &a.Procs[0], false
	}
	if p == nil {
		return []string{fg(cDim, T("no process · no memory")), "", ""}
	}
	if a.State == Finished {
		return []string{fg(cDim, T("desk empty · work done")), "", ""}
	}
	label := fmt.Sprintf("PID %d %s", p.PID, exe(p.Cmd))
	if shared {
		label = fmt.Sprintf(T("PID %d shared process"), p.PID) // subagents live inside the session's process
	} else if n := len(a.Procs) - 1; n > 0 {
		label += fmt.Sprintf(" +%d", n)
	}
	out := []string{spread(fg(cPink, label), fg(cText, fmt.Sprintf("%s %s %s", onCPU(*p), pct(p.CPU), bytesOf(p.RSS))), w)}
	for i := 0; i < 2; i++ {
		if i >= len(p.Regions) {
			out = append(out, "")
			continue
		}
		r := p.Regions[i]
		change := ""
		switch {
		case r.Delta > 0:
			change = fg(cGreen, " ▲"+bytesOf(r.Delta))
		case r.Delta < 0:
			change = fg(cRed, " ▼"+bytesOf(-r.Delta))
		}
		addr := fmt.Sprintf("0x%012x", r.Start)
		if w >= 60 {
			addr += fmt.Sprintf("–0x%012x", r.End)
		}
		col := cCyan
		if shared {
			col = cDim
		}
		size := 6
		if w >= 60 {
			size = min(30, w-64)
		}
		out = append(out, spread(fg(col, addr)+" "+meter(float64(r.RSS)/float64(max(p.RSS, 1))*100, max(size, 4), col)+fg(cDim, " "+r.Name), change+fg(cText, " "+bytesOf(r.RSS)), w))
	}
	return out
}

// onCPU names the core a process ran on, where the system tells.
func onCPU(p Proc) string {
	if p.Core < 0 {
		return ""
	}
	return fmt.Sprintf(" CPU%d", p.Core)
}

// reading formats a sensor value; zero means that the system doesn't offer it.
func reading(c lipgloss.Color, format string, v float64) string {
	if v == 0 {
		return ""
	}
	return fg(c, fmt.Sprintf(format, v))
}

func exe(cmd string) string {
	if strings.HasPrefix(cmd, `"`) { // Windows quotes a path with spaces
		cmd, _, _ = strings.Cut(cmd[1:], `"`)
	} else {
		cmd = first(strings.Fields(cmd)...)
	}
	return first(cmd[strings.LastIndexAny(cmd, `/\`)+1:], "?")
}

// ---- hand-overs ----

func (u *UI) exchange(w, h int) []string {
	ls := u.snap.Links
	in, room := w-4, h-2
	start := max(0, min(u.link-room/2, len(ls)-room))
	who := max(10, min(18, in/8))
	var lines []string
	for i := start; i < len(ls) && len(lines) < room; i++ {
		l := ls[i]
		c := linkColor[l.Kind]
		wire := newCells(8)
		for x := range wire {
			wire.set(x, '─', cLine)
		}
		wire.set(7, '▶', c)
		if time.Since(l.T) < fresh {
			wire.set(u.frame%7, '●', c)
		}
		s := fg(cDim, l.T.Local().Format("15:04:05 ")) + bold(c, fit(T(l.Kind), 8)) + bold(u.colorOf(l.FromKey), fit(l.From, who)) + " " + wire.String() + " " +
			bold(u.colorOf(l.ToKey), fit(l.To, who)) + " " + fg(cText, l.Text)
		s = spread(s, fg(cDim, " "+bytesOf(int64(l.Bytes))), in)
		if u.onLinks && i == u.link {
			s = tint(s)
		}
		lines = append(lines, s)
	}
	if len(ls) == 0 {
		lines = []string{fg(cDim, T("No hand-overs between agents yet."))}
	}
	return panel(T("DATA EXCHANGE"), fmt.Sprintf(T("task · message · report · file  %d"), len(ls)), lines, w, h, u.onLinks)
}

func (u *UI) colorOf(key string) lipgloss.Color {
	for _, a := range u.snap.Agents {
		if a.Key == key {
			return nameColor(a)
		}
	}
	return cDim
}

// ---- the machine ----

func heat(p float64) lipgloss.Color {
	switch {
	case p >= 80:
		return cRed
	case p >= 50:
		return cAmber
	case p >= 15:
		return cGreen
	}
	return cCyan
}

func meter(p float64, w int, c lipgloss.Color) string {
	n := max(0, min(w, int(p/100*float64(w)+0.5)))
	return fg(c, strings.Repeat("▰", n)) + fg(cLine, strings.Repeat("▱", w-n))
}

func bytesOf(n int64) string {
	f := float64(n)
	for _, unit := range []string{"B", "K", "M"} {
		if f < 1000 {
			if unit == "B" || f >= 10 {
				return fmt.Sprintf("%.0f%s", f, unit)
			}
			return fmt.Sprintf("%.1f%s", f, unit)
		}
		f /= 1024
	}
	return fmt.Sprintf("%.1fG", f)
}

func percent(a, b int64) float64 { return float64(a) / float64(max(b, 1)) * 100 }

func (u *UI) machine(w, h int) []string {
	m, in := u.snap.HW, w-4
	if m == nil {
		return panel(T("HARDWARE"), "", []string{"", fg(cDim, T("measuring…"))}, w, h, false)
	}
	// whose process ran on which core, and what the agents use in total
	onCore := map[int]*Agent{}
	owner := map[int]*Agent{}
	var ram int64
	for _, a := range u.snap.Agents {
		ps := a.Procs
		if !a.Sub && a.Host != nil {
			ps = append([]Proc{*a.Host}, ps...)
		}
		for _, p := range ps {
			owner[p.PID] = a
			ram += p.RSS
			if p.CPU >= 1 {
				onCore[p.Core] = a
			}
		}
	}

	hist := make([]int, 0, len(m.History))
	for _, v := range m.History[max(0, len(m.History)-max(in-24, 0)):] {
		hist = append(hist, int(v))
	}
	out := []string{rule(T("PROCESSOR"), in),
		spread(fg(cText, m.CPU), reading(heat(m.Temp-10), " %.0f°C", m.Temp)+reading(cDim, " %.1fGHz", m.MHz/1000), in),
		meter(m.Total, 12, heat(m.Total)) + bold(cText, fmt.Sprintf(" %3.0f%% ", m.Total)) + fg(cPink, sparkTo(hist, 100))}
	cols := 2
	if h < 34 {
		cols = 4
	}
	rows := (len(m.Cores) + cols - 1) / cols
	cw := in / cols
	for r := 0; r < rows; r++ {
		l := ""
		for c := 0; c < cols; c++ {
			i := c*rows + r
			if i >= len(m.Cores) {
				continue
			}
			kind := "P"
			if m.Efficient[i] {
				kind = "E"
			}
			if len(m.Efficient) == 0 {
				kind = "#"
			}
			v := m.Cores[i]
			mark := " "
			if a := onCore[i]; a != nil {
				mark = bold(nameColor(a), "◆")
			}
			bar, num := "", fg(heat(v), fmt.Sprintf("%3.0f%%", v))
			if cw >= 16 {
				bar, num = meter(v, cw-10, heat(v)), fg(cText, fmt.Sprintf("%4.0f%%", v))
			}
			l += fit(fg(cDim, fmt.Sprintf("%s%02d", kind, i))+mark+bar+num, cw)
		}
		out = append(out, l)
	}

	used := percent(m.MemUsed, m.MemTotal)
	cache := ""
	if m.MemCache > 0 {
		cache = fg(cDim, T(" cache ")+bytesOf(m.MemCache))
	}
	out = append(out, rule(T("MEMORY"), in),
		spread(fg(cDim, "RAM  ")+meter(used, max(6, in-25), heat(used)), fg(cText, fmt.Sprintf(" %s / %s", bytesOf(m.MemUsed), bytesOf(m.MemTotal))), in),
		spread(fg(cDim, "SWAP ")+meter(percent(m.SwapUsed, m.SwapTotal), max(6, in-25), cViolet), fg(cText, fmt.Sprintf(" %s / %s", bytesOf(m.SwapUsed), bytesOf(m.SwapTotal))), in),
		spread(fg(cPink, T("agents ")+bytesOf(ram)), cache, in))

	out = append(out, rule(T("GRAPHICS"), in))
	if g := m.GPU; g != nil {
		if g.Asleep {
			out = append(out, fg(cText, g.Name)+fg(cDim, T(" · asleep (saving power)")))
		} else {
			out = append(out, spread(fg(cText, g.Name), reading(heat(g.Temp-10), " %.0f°C", g.Temp)+reading(cDim, " %.0fW", g.Watts)+reading(cDim, " %.0fMHz", g.MHz), in),
				spread(fg(cDim, "GPU  ")+meter(g.Util, max(6, in-25), heat(g.Util)), fg(cText, fmt.Sprintf(" %.0f%%", g.Util)), in))
			if g.Total > 0 {
				out = append(out, spread(fg(cDim, "VRAM ")+meter(g.Used/max(g.Total, 1)*100, max(6, in-25), cViolet), fg(cText, fmt.Sprintf(" %.0fM / %.1fG", g.Used, g.Total/1024)), in))
			} else if g.Used > 0 { // the GPU uses the main memory
				out = append(out, spread(fg(cDim, "VRAM "), fg(cText, bytesOf(int64(g.Used*(1<<20)))), in))
			}
		}
	}
	if m.IGPU[1] > 0 {
		out = append(out, spread(fg(cDim, "iGPU ")+meter(m.IGPU[0]/m.IGPU[1]*100, max(6, in-25), cCyan), fg(cText, fmt.Sprintf(" %.0f/%.0fMHz", m.IGPU[0], m.IGPU[1])), in))
	} else if m.GPU == nil {
		out = append(out, fg(cDim, T("no readable graphics card")))
	}
	rate := func(v float64) string { return bytesOf(int64(v)) + "/s" }
	out = append(out, rule(T("NETWORK · DISK"), in),
		spread(fg(cGreen, "⇣ "+rate(m.Down))+" "+fg(cViolet, "⇡ "+rate(m.Up)), fg(cDim, T(" read ")+rate(m.Read)+T(" write ")+rate(m.Write)), in))

	out = append(out, rule(T("BUSIEST PROCESSES"), in))
	top := append([]Proc(nil), m.Top...)
	sort.SliceStable(top, func(i, j int) bool { return top[i].CPU > top[j].CPU })
	for _, p := range top {
		who, c := "", cText
		if a := owner[p.PID]; a != nil {
			who, c = " ◆ "+a.Name, nameColor(a)
		}
		out = append(out, spread(fg(cDim, fmt.Sprintf("%7d ", p.PID))+fg(c, p.Cmd+who), fg(heat(p.CPU), " "+pct(p.CPU))+fg(cDim, onCPU(p)), in))
	}
	load := ""
	if m.Load != "" {
		load = T("load ") + m.Load
	}
	return panel(T("HARDWARE"), load, out, w, h, false)
}

// sparkTo draws values against a fixed top, so a quiet machine looks quiet.
func sparkTo(v []int, top int) string {
	bars := []rune("▁▂▃▄▅▆▇█")
	var b strings.Builder
	for _, n := range v {
		b.WriteRune(bars[max(0, min(n, top))*(len(bars)-1)/top])
	}
	return b.String()
}
