// aiset-floor: a live terminal view of every Claude Code agent on this machine.
package main

import (
	"flag"
	"fmt"
	"os"
	"strings"
	"time"

	tea "github.com/charmbracelet/bubbletea"
)

func main() {
	hours := flag.Float64("hours", 12, "how far back to show closed sessions, in hours")
	once := flag.Bool("once", false, "print the current state and exit")
	flag.Parse()

	home, err := os.UserHomeDir()
	if err != nil {
		fmt.Fprintln(os.Stderr, "aiset-floor:", err)
		os.Exit(1)
	}
	store := NewStore(home, time.Duration(*hours*float64(time.Hour)))
	loadLang(home)
	if *once {
		printOnce(store.Scan())
		return
	}
	if _, err := tea.NewProgram(newUI(store), tea.WithAltScreen(), tea.WithFPS(15)).Run(); err != nil {
		fmt.Fprintln(os.Stderr, "aiset-floor:", err)
		os.Exit(1)
	}
}

func printOnce(s Snapshot) {
	for _, a := range s.Agents {
		fmt.Printf("%s%-11s %s [%s] %s\n", strings.Repeat("  ", a.Depth), T(stateName[a.State]), a.Name, a.Team, a.Title)
		if a.State.Active() {
			fmt.Printf("%s            └ %s\n", strings.Repeat("  ", a.Depth), a.Now)
		}
	}
}
