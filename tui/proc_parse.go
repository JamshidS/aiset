package main

import (
	"bufio"
	"bytes"
	"encoding/binary"
	"io"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"
)

// The parsers live outside the per-system files so that every system tests all of them.

// parseSmaps reads Linux's /proc/<pid>/smaps and keeps the writable areas.
func parseSmaps(r io.Reader) []Region {
	var out []Region
	writable := false
	sc := bufio.NewScanner(r)
	for sc.Scan() {
		f := strings.Fields(sc.Text())
		if len(f) >= 5 && strings.Contains(f[0], "-") {
			a, b, _ := strings.Cut(f[0], "-")
			start, e1 := strconv.ParseUint(a, 16, 64)
			end, e2 := strconv.ParseUint(b, 16, 64)
			writable = e1 == nil && e2 == nil && strings.HasPrefix(f[1], "rw")
			if writable {
				name := "anon"
				if len(f) > 5 {
					name = clean(filepath.Base(f[5]))
				}
				out = append(out, Region{Start: start, End: end, Name: name})
			}
		} else if writable && len(f) >= 2 && f[0] == "Rss:" {
			kb, _ := strconv.ParseInt(f[1], 10, 64)
			out[len(out)-1].RSS = kb * 1024
		}
	}
	return out
}

// parsePS reads "ps -axo pid=,ppid=,rss=,time=,lstart=,comm=" from macOS, run with LC_ALL=C.
func parsePS(r io.Reader) procTable {
	out := procTable{}
	sc := bufio.NewScanner(r)
	for sc.Scan() {
		f := strings.Fields(sc.Text())
		if len(f) < 10 {
			continue
		}
		pid, e1 := strconv.Atoi(f[0])
		ppid, e2 := strconv.Atoi(f[1])
		kb, e3 := strconv.ParseInt(f[2], 10, 64)
		start, e4 := time.ParseInLocation("Jan 2 15:04:05 2006", strings.Join(f[5:9], " "), time.Local)
		if e1 != nil || e2 != nil || e3 != nil || e4 != nil {
			continue
		}
		sec := 0.0
		for _, part := range strings.Split(f[3], ":") { // [hours:]minutes:seconds.hundredths
			n, _ := strconv.ParseFloat(part, 64)
			sec = sec*60 + n
		}
		name := strings.Join(f[9:], " ")
		out[pid] = procStat{ppid: ppid, core: -1, name: clean(name[strings.LastIndexByte(name, '/')+1:]),
			start: uint64(start.UnixMilli()), ticks: uint64(sec*hz + 0.5), rss: kb * 1024}
	}
	if len(out) == 0 {
		return nil
	}
	return out
}

// parseProcargs reads macOS's kern.procargs2: the argument count, the program's path, the arguments, then the
// environment, which may hold secrets and is never returned.
func parseProcargs(b []byte) string {
	if len(b) < 4 {
		return ""
	}
	n := int(binary.LittleEndian.Uint32(b))
	_, b, _ = bytes.Cut(b[4:], []byte{0})
	b = bytes.TrimLeft(b, "\x00")
	var args []string
	for ; n > 0 && len(b) > 0; n-- {
		var a []byte
		a, b, _ = bytes.Cut(b, []byte{0})
		args = append(args, string(a))
	}
	return strings.Join(args, " ")
}

var (
	ioregModel = regexp.MustCompile(`"model" = <?"([^"]+)"`)
	ioregUtil  = regexp.MustCompile(`"Device Utilization %"=(\d+)`)
	ioregMem   = regexp.MustCompile(`"In use system memory"=(\d+)`)
)

// parseIOReg reads "ioreg -r -d 1 -w 0 -c IOAccelerator" from macOS.
func parseIOReg(s string) *GPU {
	util := ioregUtil.FindStringSubmatch(s)
	if util == nil {
		return nil
	}
	g := &GPU{Name: "GPU"}
	g.Util, _ = strconv.ParseFloat(util[1], 64)
	if m := ioregModel.FindStringSubmatch(s); m != nil {
		g.Name = clean(m[1])
	}
	if m := ioregMem.FindStringSubmatch(s); m != nil {
		n, _ := strconv.ParseFloat(m[1], 64)
		g.Used = n / (1 << 20)
	}
	return g
}
