package main

import "strings"

func loadAverage() string { return "" } // Windows has none

// realAdapter leaves out loopback and virtual switches, whose traffic is counted on the real adapter too.
func realAdapter(name string) bool {
	return !strings.Contains(name, "loopback") && !strings.Contains(name, "vethernet")
}

func readGPU(*GPU) *GPU { return nvidia() }
