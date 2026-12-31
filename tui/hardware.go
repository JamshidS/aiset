package main

import (
	"context"
	"os/exec"
	"sort"
	"strconv"
	"strings"
	"time"
)

type Hardware struct {
	CPU         string
	Cores       []float64 // percent busy per logical CPU
	Efficient   map[int]bool
	Total       float64
	History     []float64
	MHz         float64
	Temp        float64
	Load        string
	MemTotal    int64
	MemUsed     int64
	MemCache    int64
	SwapTotal   int64
	SwapUsed    int64
	GPU         *GPU
	IGPU        [2]float64 // Intel graphics clock: current and maximum MHz
	Down, Up    float64    // bytes per second
	Read, Write float64
	Top         []Proc
}

type GPU struct {
	Name                           string
	Asleep                         bool
	Util, Used, Total, Temp, Watts float64 // memory in MiB
	MHz                            float64
}

// sampled is a memory map and when it was read.
type sampled struct {
	at   time.Time
	list []Region
}

// probe turns the system's running counters into rates. It is used only from Store.Scan.
type probe struct {
	areas   map[int]sampled
	at      time.Time
	ticks   map[int]procStat
	cpu     map[int]float64
	mem     map[int]map[uint64]int64
	hwAt    time.Time
	cores   [][2]uint64 // busy, total
	io      [4]uint64
	history []float64
	gpu     *GPU
	gpuAt   time.Time
	model   string
	eff     map[int]bool
}

func (p *probe) tick(t procTable, now time.Time) {
	cpu := map[int]float64{}
	if sec := now.Sub(p.at).Seconds(); sec > 0 && p.ticks != nil {
		for pid, s := range t {
			if old, ok := p.ticks[pid]; ok && old.start == s.start && s.ticks >= old.ticks {
				cpu[pid] = float64(s.ticks-old.ticks) / hz / sec * 100
			}
		}
	}
	if p.mem == nil {
		p.mem, p.areas = map[int]map[uint64]int64{}, map[int]sampled{}
	}
	for pid := range p.mem {
		if _, ok := t[pid]; !ok {
			delete(p.mem, pid)
			delete(p.areas, pid)
		}
	}
	p.at, p.ticks, p.cpu = now, t, cpu
}

func (p *probe) hardware(t procTable, now time.Time) *Hardware {
	if p.model == "" {
		p.model, p.eff = cpuModel()
		p.model = first(strings.NewReplacer("(R)", "", "(TM)", "", "Intel Core ", "").Replace(clean(strings.TrimSpace(p.model))), "CPU")
	}
	if now.Sub(p.hwAt) > 10*time.Second { // no recent sample to compare with: take one now
		p.cores, p.io, p.hwAt = readCores(), readIO(), now
		time.Sleep(200 * time.Millisecond)
		now = time.Now()
	}
	h := &Hardware{CPU: p.model, Efficient: p.eff, Load: loadAverage()}
	sec := now.Sub(p.hwAt).Seconds()

	cores, io := readCores(), readIO()
	for i, c := range cores {
		use := 0.0
		if i < len(p.cores) && c[1] > p.cores[i][1] && c[0] >= p.cores[i][0] {
			use = float64(c[0]-p.cores[i][0]) / float64(c[1]-p.cores[i][1]) * 100
		}
		if i == 0 {
			h.Total = use
		} else {
			h.Cores = append(h.Cores, use)
		}
	}
	p.history = append(p.history, h.Total)
	p.history = p.history[max(0, len(p.history)-60):]
	h.History = append([]float64(nil), p.history...)

	readSensors(h)
	readMemory(h)

	if sec > 0 {
		for i, dst := range []*float64{&h.Down, &h.Up, &h.Read, &h.Write} {
			if io[i] >= p.io[i] {
				*dst = float64(io[i]-p.io[i]) / sec
			}
		}
	}
	if now.Sub(p.gpuAt) >= 3*time.Second {
		p.gpu, p.gpuAt = readGPU(p.gpu), now
	}
	h.GPU = p.gpu

	for pid, c := range p.cpu {
		if c >= 0.5 {
			s := t[pid]
			h.Top = append(h.Top, Proc{PID: pid, Cmd: s.name, CPU: c, RSS: s.rss, Core: s.core})
		}
	}
	sort.Slice(h.Top, func(i, j int) bool {
		if h.Top[i].CPU != h.Top[j].CPU {
			return h.Top[i].CPU > h.Top[j].CPU
		}
		return h.Top[i].PID < h.Top[j].PID
	})
	h.Top = h.Top[:min(len(h.Top), 8)]
	p.hwAt, p.cores, p.io = now, cores, io
	return h
}

// nvidia asks nvidia-smi, which the driver installs on Linux and Windows.
func nvidia() *GPU {
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
	defer cancel()
	b, err := exec.CommandContext(ctx, "nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw,clocks.gr",
		"--format=csv,noheader,nounits").Output()
	if err != nil {
		return nil
	}
	line, _, _ := strings.Cut(string(b), "\n")
	f := strings.Split(line, ", ")
	if len(f) < 7 {
		return nil
	}
	n := func(i int) float64 { v, _ := strconv.ParseFloat(strings.TrimSpace(f[i]), 64); return v }
	return &GPU{Name: strings.NewReplacer("NVIDIA ", "", "GeForce ", "", " Laptop GPU", "").Replace(clean(f[0])),
		Util: n(1), Used: n(2), Total: n(3), Temp: n(4), Watts: n(5), MHz: n(6)}
}
