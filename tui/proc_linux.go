package main

import (
	"os"
	"strconv"
	"strings"
	"time"
)

// readProcs lists processes from /proc.
func readProcs() procTable {
	d, err := os.Open("/proc")
	if err != nil {
		return nil
	}
	names, _ := d.Readdirnames(-1)
	d.Close()
	out := procTable{}
	page := int64(os.Getpagesize())
	for _, name := range names {
		pid, err := strconv.Atoi(name)
		if err != nil {
			continue
		}
		b, err := os.ReadFile("/proc/" + name + "/stat")
		if err != nil {
			continue
		}
		s := string(b)
		i, j := strings.IndexByte(s, '('), strings.LastIndexByte(s, ')') // the name may contain spaces and parentheses
		if i < 0 || j < i {
			continue
		}
		v := strings.Fields(s[j+1:])
		if len(v) < 37 {
			continue
		}
		num := func(i int) uint64 { n, _ := strconv.ParseUint(v[i], 10, 64); return n }
		out[pid] = procStat{ppid: int(num(1)), core: int(num(36)), name: clean(s[i+1 : j]),
			start: num(19), ticks: num(11) + num(12), rss: int64(num(21)) * page}
	}
	if len(out) == 0 {
		return nil
	}
	return out
}

func rawCmdline(pid int) string {
	b, _ := os.ReadFile("/proc/" + strconv.Itoa(pid) + "/cmdline")
	return strings.ReplaceAll(string(b), "\x00", " ")
}

func readRegions(pid int) []Region {
	f, err := os.Open("/proc/" + strconv.Itoa(pid) + "/smaps")
	if err != nil {
		return nil
	}
	defer f.Close()
	return parseSmaps(f)
}

// ages returns how long a process has been running at now.
func ages(time.Time) func(procStat) time.Duration {
	b, _ := os.ReadFile("/proc/uptime")
	up, _ := strconv.ParseFloat(first(strings.Fields(string(b)+" 0")...), 64)
	return func(p procStat) time.Duration {
		return time.Duration((up - float64(p.start)/hz) * float64(time.Second))
	}
}

// sameProcess: the start time tells a reused pid from the process that opened the session.
func sameProcess(v session, p procStat) bool {
	return v.ProcStart == "" || v.ProcStart == strconv.FormatUint(p.start, 10)
}
