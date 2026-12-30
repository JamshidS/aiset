package main

import (
	"bytes"
	"context"
	"os"
	"os/exec"
	"sync"
	"time"
	"unsafe"

	"github.com/ebitengine/purego"
	"golang.org/x/sys/unix"
)

// readProcs asks ps, which may read every user's processes; a normal program may only read its own user's.
func readProcs() procTable {
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	c := exec.CommandContext(ctx, "/bin/ps", "-axo", "pid=,ppid=,rss=,time=,lstart=,comm=")
	c.Env = append(os.Environ(), "LC_ALL=C")
	b, err := c.Output()
	if err != nil {
		return nil
	}
	return parsePS(bytes.NewReader(b))
}

func rawCmdline(pid int) string {
	b, err := unix.SysctlRaw("kern.procargs2", pid)
	if err != nil {
		return ""
	}
	return parseProcargs(b)
}

// regionInfo is struct proc_regioninfo from <sys/proc_info.h>.
type regionInfo struct {
	Protection, MaxProtection, Inheritance, Flags uint32
	Offset                                        uint64
	Behavior, UserWired, Tag, Resident            uint32
	_                                             [10]uint32
	Address, Size                                 uint64
}

var procPidinfo = sync.OnceValue(func() (f func(pid, flavor int32, arg uint64, buf unsafe.Pointer, size int32) int32) {
	lib, err := purego.Dlopen("/usr/lib/libSystem.B.dylib", purego.RTLD_LAZY|purego.RTLD_GLOBAL)
	if err != nil {
		return nil
	}
	purego.RegisterLibFunc(&f, lib, "proc_pidinfo")
	return f
})

// readRegions walks the process's memory map. macOS allows it for the user's own processes, without pausing them.
func readRegions(pid int) []Region {
	info := procPidinfo()
	if info == nil {
		return nil
	}
	const pidRegionInfo, protWrite = 7, 2
	page := int64(os.Getpagesize())
	var out []Region
	var r regionInfo
	size := int32(unsafe.Sizeof(r))
	for at, n := uint64(0), 0; n < 200_000 && info(int32(pid), pidRegionInfo, at, unsafe.Pointer(&r), size) == size; n++ {
		if r.Address+r.Size <= at {
			break
		}
		at = r.Address + r.Size
		if r.Protection&protWrite != 0 {
			name := "anon"
			switch {
			case r.Tag >= 1 && r.Tag <= 12: // VM_MEMORY_MALLOC*
				name = "malloc"
			case r.Tag == 30: // VM_MEMORY_STACK
				name = "[stack]"
			}
			out = append(out, Region{Start: r.Address, End: at, Name: name, RSS: int64(r.Resident) * page})
		}
	}
	return out
}
