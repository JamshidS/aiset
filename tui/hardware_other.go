//go:build !linux

package main

import (
	"strings"

	"github.com/shirou/gopsutil/v4/cpu"
	"github.com/shirou/gopsutil/v4/disk"
	"github.com/shirou/gopsutil/v4/mem"
	"github.com/shirou/gopsutil/v4/net"
)

// cpuModel returns the processor's name; which cores are efficiency cores isn't read here.
func cpuModel() (string, map[int]bool) {
	if c, _ := cpu.Info(); len(c) > 0 {
		return c[0].ModelName, nil
	}
	return "", nil
}

// readSensors does nothing: temperature and current clock need administrator rights on macOS and Windows.
func readSensors(*Hardware) {}

func readMemory(h *Hardware) {
	if m, err := mem.VirtualMemory(); err == nil {
		h.MemTotal, h.MemUsed = int64(m.Total), int64(m.Total-min(m.Available, m.Total))
	}
	if m, err := mem.SwapMemory(); err == nil {
		h.SwapTotal, h.SwapUsed = int64(m.Total), int64(m.Used)
	}
}

// readCores returns busy and total ticks: all CPUs together first, then each one.
func readCores() [][2]uint64 {
	ts, err := cpu.Times(true)
	if err != nil {
		return nil
	}
	cores := make([][2]uint64, 1, len(ts)+1)
	for _, t := range ts {
		busy := uint64((t.User + t.System + t.Nice) * 1000)
		c := [2]uint64{busy, busy + uint64(t.Idle*1000)}
		cores[0][0] += c[0]
		cores[0][1] += c[1]
		cores = append(cores, c)
	}
	return cores
}

// readIO returns bytes received, sent, read and written since boot.
func readIO() [4]uint64 {
	var io [4]uint64
	nets, _ := net.IOCounters(true)
	for _, n := range nets {
		if realAdapter(strings.ToLower(n.Name)) {
			io[0] += n.BytesRecv
			io[1] += n.BytesSent
		}
	}
	disks, _ := disk.IOCounters()
	for _, d := range disks {
		io[2] += d.ReadBytes
		io[3] += d.WriteBytes
	}
	return io
}
