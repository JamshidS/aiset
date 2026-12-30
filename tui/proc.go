package main

import (
	"encoding/base64"
	"sort"
	"strings"
	"time"
	"unicode"
	"unicode/utf16"
)

// Proc is an operating-system process: a Claude session, or something its shell commands started.
type Proc struct {
	PID     int
	Cmd     string
	Age     time.Duration
	CPU     float64 // percent of one core
	RSS     int64
	Core    int      // logical CPU it last ran on; -1 where the system doesn't tell (macOS, Windows)
	Regions []Region // largest writable memory areas, only while the workspace view is open
}

// Region is one mapping of a process, with real virtual addresses.
type Region struct {
	Start, End uint64
	Name       string
	RSS, Delta int64 // resident bytes, and the change since the previous sample
}

type procStat struct {
	ppid, core int
	name       string
	start      uint64 // Linux: clock ticks since boot, as in the session file; elsewhere: Unix milliseconds
	ticks      uint64 // CPU time used, in 1/hz seconds
	rss        int64
}

type procTable map[int]procStat

const hz = 100 // Linux USER_HZ, fixed at 100 on every architecture Go supports; other systems are converted to it

// assignProcs gives each agent of one session the processes its own shell commands started.
// Subagents run inside the session's process, so a shell is matched to an agent by the command it was given;
// one that matches nobody stays with the session.
func (s *Store) assignProcs(group []*Agent, t procTable, now time.Time) {
	lead := group[0]
	age := ages(now)
	deep := s.deep.Load()
	make := func(pid int, cmd string) Proc {
		p := t[pid]
		return Proc{PID: pid, Cmd: cmd, Age: max(0, age(p)),
			CPU: s.probe.cpu[pid], RSS: p.rss, Core: p.core}
	}
	host := make(lead.PID, "claude")
	if deep {
		host.Regions = s.probe.regions(lead.PID)
	}
	for _, a := range group {
		a.Host = &host
	}
	kids := map[int][]int{}
	for pid, p := range t {
		kids[p.ppid] = append(kids[p.ppid], pid)
	}
	for _, shell := range kids[lead.PID] {
		raw, ok := shellCommand(rawCmdline(shell))
		if !ok { // an MCP server or similar
			continue
		}
		a := ownerOf(raw, group)
		var walk func(pid int)
		walk = func(pid int) {
			for _, k := range kids[pid] {
				if c := rawCmdline(k); c != "" && !strings.Contains(c, "shell-snapshots") {
					a.Procs = append(a.Procs, make(k, oneLine(clean(c))))
				}
				walk(k)
			}
		}
		walk(shell)
	}
	for _, a := range group {
		sort.Slice(a.Procs, func(i, j int) bool {
			if a.Procs[i].RSS != a.Procs[j].RSS {
				return a.Procs[i].RSS > a.Procs[j].RSS
			}
			return a.Procs[i].PID < a.Procs[j].PID
		})
		for i := range a.Procs {
			if deep && i < 2 {
				a.Procs[i].Regions = s.probe.regions(a.Procs[i].PID)
			}
		}
	}
}

func isShell(tool string) bool { return tool == "Bash" || tool == "PowerShell" }

// shellCommand tells whether a child of Claude Code is one of its shells, and returns the text to match with the log.
func shellCommand(raw string) (string, bool) {
	if strings.Contains(raw, "shell-snapshots") {
		return raw, true
	}
	name := strings.TrimSuffix(strings.ToLower(exe(raw)), ".exe")
	if name != "powershell" && name != "pwsh" {
		return "", false
	}
	f := strings.Fields(raw)
	for i := 1; i < len(f)-1; i++ {
		if strings.EqualFold(f[i], "-EncodedCommand") { // base64 of UTF-16LE
			b, err := base64.StdEncoding.DecodeString(f[i+1])
			if err != nil {
				break
			}
			u := make([]uint16, len(b)/2)
			for j := range u {
				u[j] = uint16(b[2*j]) | uint16(b[2*j+1])<<8
			}
			return string(utf16.Decode(u)), true
		}
	}
	return raw, true
}

func ownerOf(shell string, group []*Agent) *Agent {
	hay, best, size := letters(shell), group[0], 0
	for _, a := range group {
		for _, o := range a.Ops {
			if !isShell(o.Tool) || (o.Done && !o.Bg) {
				continue
			}
			cmd := o.Detail
			if strings.HasPrefix(cmd, "# ") { // our own description line
				_, cmd, _ = strings.Cut(cmd, "\n")
			}
			want := letters(limit(cmd, 400))
			// a very short command would also match the shell's own set-up code
			if len(want) >= 8 && len(want) > size && strings.Contains(hay, want) {
				best, size = a, len(want)
			}
		}
	}
	return best
}

// letters drops quoting and punctuation, which differ between the log and the shell's command line.
func letters(s string) string {
	return strings.Map(func(r rune) rune {
		if r < unicode.MaxASCII && (unicode.IsLetter(r) || unicode.IsDigit(r)) {
			return r
		}
		return -1
	}, s)
}

// regions returns the writable areas holding the most physical memory.
func (p *probe) regions(pid int) []Region {
	if c, ok := p.areas[pid]; ok && p.at.Sub(c.at) < 2500*time.Millisecond { // walking a large process's map is costly
		return c.list
	}
	all := readRegions(pid)
	if len(all) == 0 {
		return nil
	}
	prev, next := p.mem[pid], map[uint64]int64{}
	for i := range all {
		r := &all[i]
		if old, ok := prev[r.Start]; ok {
			r.Delta = r.RSS - old
		} else if prev != nil {
			r.Delta = r.RSS
		}
		next[r.Start] = r.RSS
	}
	p.mem[pid] = next
	sort.Slice(all, func(i, j int) bool {
		if all[i].RSS != all[j].RSS {
			return all[i].RSS > all[j].RSS
		}
		return all[i].Start < all[j].Start
	})
	all = all[:min(len(all), 6)]
	p.areas[pid] = sampled{p.at, all}
	return all
}
