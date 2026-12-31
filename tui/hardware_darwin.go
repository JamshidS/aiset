package main

import (
	"context"
	"fmt"
	"os/exec"
	"strings"
	"time"

	"github.com/shirou/gopsutil/v4/load"
)

func loadAverage() string {
	a, err := load.Avg()
	if err != nil {
		return ""
	}
	return fmt.Sprintf("%.2f %.2f %.2f", a.Load1, a.Load5, a.Load15)
}

// realAdapter leaves out loopback, bridges and tunnels, whose traffic is counted on the real adapter too.
func realAdapter(name string) bool { return strings.HasPrefix(name, "en") }

func readGPU(*GPU) *GPU {
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
	defer cancel()
	b, err := exec.CommandContext(ctx, "/usr/sbin/ioreg", "-r", "-d", "1", "-w", "0", "-c", "IOAccelerator").Output()
	if err != nil {
		return nil
	}
	return parseIOReg(string(b))
}
