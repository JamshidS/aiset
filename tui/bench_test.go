package main

import (
	"os"
	"testing"
	"time"

	tea "github.com/charmbracelet/bubbletea"
)

func benchUI(b *testing.B, grid bool) {
	home, _ := os.UserHomeDir()
	s := NewStore(home, 12*time.Hour)
	s.deep.Store(grid)
	u := newUI(s)
	u.grid = grid
	u.Update(tea.WindowSizeMsg{Width: 170, Height: 50})
	u.Update(snapMsg(s.Scan()))
	for b.Loop() {
		u.View()
	}
}

func BenchmarkViewList(b *testing.B) { benchUI(b, false) }
func BenchmarkViewGrid(b *testing.B) { benchUI(b, true) }
func BenchmarkScan(b *testing.B) {
	home, _ := os.UserHomeDir()
	s := NewStore(home, 12*time.Hour)
	s.Scan()
	for b.Loop() {
		s.Scan()
	}
}
