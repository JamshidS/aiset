//go:build !linux

package main

import "time"

// ages returns how long a process has been running at now.
func ages(now time.Time) func(procStat) time.Duration {
	return func(p procStat) time.Duration { return now.Sub(time.UnixMilli(int64(p.start))) }
}

// sameProcess: a process started after the session was opened only reuses its pid.
func sameProcess(v session, p procStat) bool {
	return v.StartedAt == 0 || p.start == 0 || int64(p.start) <= v.StartedAt+5000
}
