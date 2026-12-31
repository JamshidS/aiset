package main

import (
	"path/filepath"
	"strconv"
	"strings"
)

func number(path string) float64 {
	n, _ := strconv.ParseFloat(text(path), 64)
	return n
}

// cpuModel returns the processor's name and which logical CPUs are efficiency cores.
func cpuModel() (string, map[int]bool) {
	name := ""
	for _, l := range strings.Split(text("/proc/cpuinfo"), "\n") {
		if k, v, _ := strings.Cut(l, ":"); strings.TrimSpace(k) == "model name" {
			name = v
			break
		}
	}
	return name, cpuList(text("/sys/devices/cpu_atom/cpus"))
}

// cpuList parses "12-19,22".
func cpuList(s string) map[int]bool {
	out := map[int]bool{}
	for _, part := range strings.Split(s, ",") {
		a, b, ranged := strings.Cut(part, "-")
		lo, err := strconv.Atoi(a)
		if err != nil {
			continue
		}
		hi := lo
		if ranged {
			hi, _ = strconv.Atoi(b)
		}
		for i := lo; i <= hi; i++ {
			out[i] = true
		}
	}
	return out
}

func loadAverage() string {
	return strings.Join(strings.Fields(text("/proc/loadavg") + " - - -")[:3], " ")
}

// readSensors fills in the clock speeds and the temperature.
func readSensors(h *Hardware) {
	freqs, _ := filepath.Glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq")
	for _, f := range freqs {
		h.MHz = max(h.MHz, number(f)/1000)
	}
	mons, _ := filepath.Glob("/sys/class/hwmon/*")
	for _, m := range mons {
		if n := text(m + "/name"); n == "coretemp" || n == "k10temp" || n == "zenpower" {
			h.Temp = number(m+"/temp1_input") / 1000
		}
	}
	for _, g := range []string{"/sys/class/drm/card0/gt/gt0/", "/sys/class/drm/card1/gt/gt0/", "/sys/class/drm/card2/gt/gt0/"} {
		if m := number(g + "rps_max_freq_mhz"); m > 0 {
			h.IGPU = [2]float64{number(g + "rps_act_freq_mhz"), m}
		}
	}
}

func readMemory(h *Hardware) {
	mem := map[string]int64{}
	for _, l := range strings.Split(text("/proc/meminfo"), "\n") {
		if f := strings.Fields(l); len(f) >= 2 {
			n, _ := strconv.ParseInt(f[1], 10, 64)
			mem[strings.TrimSuffix(f[0], ":")] = n * 1024
		}
	}
	h.MemTotal, h.MemUsed = mem["MemTotal"], mem["MemTotal"]-mem["MemAvailable"]
	h.MemCache = mem["Buffers"] + mem["Cached"] + mem["SReclaimable"]
	h.SwapTotal, h.SwapUsed = mem["SwapTotal"], mem["SwapTotal"]-mem["SwapFree"]
}

// readGPU leaves a powered-down laptop card asleep: asking would wake it and drain the battery.
func readGPU(last *GPU) *GPU {
	states, _ := filepath.Glob("/sys/bus/pci/drivers/nvidia/0000:*/power/runtime_status")
	if len(states) > 0 && text(states[0]) == "suspended" {
		g := GPU{Name: "NVIDIA", Asleep: true}
		if last != nil {
			g.Name = last.Name
		}
		return &g
	}
	return nvidia()
}

// readCores returns busy and total ticks: all CPUs together first, then each one.
func readCores() [][2]uint64 {
	var cores [][2]uint64
	for _, l := range strings.Split(text("/proc/stat"), "\n") {
		f := strings.Fields(l)
		if len(f) < 9 || !strings.HasPrefix(f[0], "cpu") {
			continue
		}
		var c [2]uint64
		for i := 1; i <= 8; i++ {
			n, _ := strconv.ParseUint(f[i], 10, 64)
			c[1] += n
			if i != 4 && i != 5 { // idle, iowait
				c[0] += n
			}
		}
		cores = append(cores, c)
	}
	return cores
}

// readIO returns bytes received, sent, read and written since boot.
func readIO() [4]uint64 {
	var io [4]uint64
	add := func(i int, path string) { io[i] += uint64(number(path)) }
	nets, _ := filepath.Glob("/sys/class/net/*/device") // real adapters only, no bridges or tunnels
	for _, n := range nets {
		add(0, filepath.Dir(n)+"/statistics/rx_bytes")
		add(1, filepath.Dir(n)+"/statistics/tx_bytes")
	}
	disks, _ := filepath.Glob("/sys/block/*/device")
	for _, d := range disks {
		if f := strings.Fields(text(filepath.Dir(d) + "/stat")); len(f) > 6 {
			r, _ := strconv.ParseUint(f[2], 10, 64)
			w, _ := strconv.ParseUint(f[6], 10, 64)
			io[2], io[3] = io[2]+r*512, io[3]+w*512
		}
	}
	return io
}
