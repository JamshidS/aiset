package main

import (
	"fmt"
	"os"
	"os/exec"
	"runtime"
	"strings"
	"testing"
	"time"
	"unsafe"
)

// TestMain lets the test program also play a shell and the command that shell runs, on every system.
func TestMain(m *testing.M) {
	switch os.Getenv("FLOOR_HELPER") {
	case "shell":
		c := exec.Command(os.Args[0], "the", "real", "command")
		c.Env = append(os.Environ(), "FLOOR_HELPER=command")
		c.Stdin, c.Stdout = os.Stdin, os.Stdout
		_ = c.Run()
		os.Exit(0)
	case "command":
		fmt.Println("ready")
		_, _ = os.Stdin.Read(make([]byte, 1)) // until the test closes it
		os.Exit(0)
	}
	os.Exit(m.Run())
}

// The test is the Claude session: it starts a shell for Ada's command, and that shell starts a program.
func TestRunningCommandAppearsAtItsAgent(t *testing.T) {
	c := exec.Command(os.Args[0], "-c", "source /x/.claude/shell-snapshots/a.sh && eval 'go test ./internal/login'")
	c.Env = append(os.Environ(), "FLOOR_HELPER=shell", "FLOOR_SECRET=hunter2")
	in, _ := c.StdinPipe()
	out, _ := c.StdoutPipe()
	if err := c.Start(); err != nil {
		t.Fatal(err)
	}
	defer func() { in.Close(); _ = c.Wait() }()
	if _, err := out.Read(make([]byte, 5)); err != nil {
		t.Fatal(err)
	}

	s, sub := world(t)
	put(t, sub, line("user", "Do it")+call("b2", "Bash", map[string]any{"command": "go test ./internal/login"}))
	s.deep.Store(true)
	as := s.Scan().Agents
	if len(as) != 2 || len(as[0].Procs) != 0 || len(as[1].Procs) != 1 {
		t.Fatalf("processes: %+v / %+v", as[0].Procs, as[len(as)-1].Procs)
	}
	p := as[1].Procs[0]
	if !strings.HasSuffix(p.Cmd, "the real command") || p.RSS <= 0 || p.Age > time.Minute || len(p.Regions) == 0 || p.Regions[0].RSS <= 0 {
		t.Errorf("%+v", p)
	}
	if raw := rawCmdline(c.Process.Pid); !strings.Contains(raw, "shell-snapshots") || strings.Contains(raw, "hunter2") {
		t.Errorf("command line: %q", raw)
	}
	if h := as[0].Host; h == nil || h.PID != os.Getpid() || len(h.Regions) == 0 {
		t.Errorf("host: %+v", h)
	}
}

var sink uint64

func TestMachineReadings(t *testing.T) {
	big := make([]byte, 64<<20)
	for i := range big {
		big[i] = 1
	}
	var p probe
	p.tick(readProcs(), time.Now())
	for end := time.Now().Add(400 * time.Millisecond); time.Now().Before(end); {
		sink++
	}
	now := time.Now()
	procs := readProcs()
	p.tick(procs, now)
	me, ok := procs[os.Getpid()]
	if age := ages(now)(me); !ok || me.ppid != os.Getppid() || me.rss < 64<<20 || age < -2*time.Second || age > 10*time.Minute {
		t.Errorf("own process: %+v, age %v", me, age)
	}
	if c := p.cpu[os.Getpid()]; c < 20 || c > 100*float64(runtime.NumCPU()) {
		t.Errorf("own CPU use: %.1f%%", c)
	}

	at, found := uint64(uintptr(unsafe.Pointer(&big[len(big)/2]))), false
	for _, r := range readRegions(os.Getpid()) {
		if r.Start <= at && at < r.End {
			found = r.RSS > 0
		}
	}
	if !found {
		t.Errorf("no resident area holds address %#x", at)
	}
	runtime.KeepAlive(big)

	h := p.hardware(procs, now)
	if len(h.Cores) != runtime.NumCPU() || h.CPU == "" || h.MemTotal < 1<<29 || h.MemUsed <= 0 || h.MemUsed >= h.MemTotal {
		t.Errorf("hardware: %+v", h)
	}
	for _, c := range append(h.Cores, h.Total) {
		if c < 0 || c > 100 {
			t.Errorf("core at %.1f%%", c)
		}
	}
	if io := readIO(); io[2]+io[3] == 0 {
		t.Logf("no disk traffic readable here: %v", io) // some virtual machines hide it
	}
	t.Logf("%s, load %q, memory %d/%d, GPU %+v, top %+v", h.CPU, h.Load, h.MemUsed, h.MemTotal, h.GPU, h.Top)
}

func TestReusedPidIsNotTheSession(t *testing.T) {
	p := readProcs()[os.Getpid()]
	v := session{PID: os.Getpid(), StartedAt: time.Now().UnixMilli()}
	if runtime.GOOS == "linux" {
		v.ProcStart = fmt.Sprint(p.start)
	}
	if !sameProcess(v, p) {
		t.Error("own session not recognised")
	}
	v.StartedAt -= int64(24 * time.Hour / time.Millisecond)
	v.ProcStart = "1"
	if sameProcess(v, p) {
		t.Error("a session older than its process")
	}
}

func TestMacParsers(t *testing.T) {
	ps := parsePS(strings.NewReader(`  501     1  20480   1:02.50 Wed Dec 30 10:11:12 2026     /Applications/My App.app/Contents/MacOS/My App
   77   501    512 101:00.00 Tue Dec  1 01:02:03 2026     -zsh
garbage
`))
	a, b := ps[501], ps[77]
	if len(ps) != 2 || a.ppid != 1 || a.rss != 20<<20 || a.ticks != 6250 || a.name != "My App" || a.core != -1 || b.ticks != 606000 || b.name != "-zsh" {
		t.Errorf("%+v", ps)
	}
	if want := time.Date(2026, 12, 30, 10, 11, 12, 0, time.Local).UnixMilli(); int64(a.start) != want {
		t.Errorf("start %d, want %d", a.start, want)
	}
	if got := parseProcargs([]byte("\x02\x00\x00\x00/bin/zsh\x00\x00\x00zsh\x00a b\x00TOKEN=secret\x00")); got != "zsh a b" {
		t.Errorf("%q", got)
	}
	g := parseIOReg(`  "model" = "Apple M2"
  "PerformanceStatistics" = {"In use system memory"=104857600,"Device Utilization %"=37}`)
	if g == nil || g.Name != "Apple M2" || g.Util != 37 || g.Used != 100 {
		t.Errorf("%+v", g)
	}
}

func TestWindowsShellsAndPaths(t *testing.T) {
	if got := exe(`"C:\Program Files\nodejs\node.exe" x.js`); got != "node.exe" {
		t.Errorf("%q", got)
	}
	enc := "ZwBvACAAdABlAHMAdAA=" // "go test"
	if got, ok := shellCommand(`C:\Windows\powershell.exe -NoProfile -EncodedCommand ` + enc); !ok || got != "go test" {
		t.Errorf("%q %v", got, ok)
	}
	if _, ok := shellCommand(`cmd.exe /c npx some-mcp-server`); ok {
		t.Error("an MCP server taken for a shell")
	}
	if got := fileKey(`C:\w\.claude\team\tasks\a\brief.md`); got != "tasks/a/brief.md" {
		t.Errorf("%q", got)
	}
	if rel, ok := within("/w/shop/api/x.go", "/w/shop/"); !ok || rel != "api/x.go" {
		t.Errorf("%q %v", rel, ok)
	}
	if _, ok := within("/w/shopping", "/w/shop"); ok {
		t.Error("/w/shopping is not inside /w/shop")
	}
	if runtime.GOOS == "windows" {
		if rel, ok := within(`c:\W\Shop\api\x.go`, `C:\w\shop`); !ok || rel != "api/x.go" {
			t.Errorf("%q %v", rel, ok)
		}
	}
}
