package main

import (
	"runtime"
	"sort"
	"unsafe"

	"golang.org/x/sys/windows"
)

// readProcs lists every process with one system call.
func readProcs() procTable {
	size := uint32(1 << 20)
	var buf []uint64 // 8-byte aligned, as the structures need
	for try := 0; ; try++ {
		buf = make([]uint64, size/8+1)
		var need uint32
		err := windows.NtQuerySystemInformation(windows.SystemProcessInformation, unsafe.Pointer(&buf[0]), uint32(len(buf)*8), &need)
		if err == nil {
			break
		}
		if err != windows.STATUS_INFO_LENGTH_MISMATCH || try == 5 {
			return nil
		}
		size = max(need, size) + 1<<16 // processes may start in between
	}
	out := procTable{}
	for at := unsafe.Pointer(&buf[0]); ; {
		p := (*windows.SYSTEM_PROCESS_INFORMATION)(at)
		if pid := int(p.UniqueProcessID); pid != 0 { // 0 is the idle time
			const epoch = 116444736000000000 // 1970 in 100 ns units since 1601
			out[pid] = procStat{ppid: int(p.InheritedFromUniqueProcessID), core: -1, name: clean(p.ImageName.String()),
				start: uint64(max(0, (p.CreateTime-epoch)/10_000)), ticks: uint64(p.UserTime+p.KernelTime) / (10_000_000 / hz),
				rss: int64(p.WorkingSetSize)}
		}
		if p.NextEntryOffset == 0 {
			break
		}
		at = unsafe.Add(at, p.NextEntryOffset)
	}
	runtime.KeepAlive(buf)
	// Windows keeps the pid of a parent that has ended, and may give that pid to a newer process.
	for pid, p := range out {
		if parent, ok := out[p.ppid]; ok && parent.start > p.start {
			p.ppid = 0
			out[pid] = p
		}
	}
	return out
}

func rawCmdline(pid int) string {
	h, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, uint32(pid))
	if err != nil {
		return ""
	}
	defer windows.CloseHandle(h)
	buf := make([]uint64, (1<<16+64)/8) // the longest command line is 32767 UTF-16 units
	var n uint32
	if windows.NtQueryInformationProcess(h, windows.ProcessCommandLineInformation, unsafe.Pointer(&buf[0]), uint32(len(buf)*8), &n) != nil {
		return ""
	}
	s := (*windows.NTUnicodeString)(unsafe.Pointer(&buf[0])).String()
	runtime.KeepAlive(buf)
	return s
}

var queryWorkingSet = windows.NewLazySystemDLL("kernel32.dll").NewProc("K32QueryWorkingSet")

// workingSet returns the addresses of the pages in physical memory, in order.
func workingSet(h windows.Handle) []uintptr {
	for n, try := 1<<16, 0; try < 5; try++ {
		buf := make([]uintptr, n+1) // the count, then one entry per page
		ok, _, _ := queryWorkingSet.Call(uintptr(h), uintptr(unsafe.Pointer(&buf[0])), uintptr(len(buf))*unsafe.Sizeof(buf[0]))
		if ok != 0 {
			pages := buf[1 : 1+min(int(buf[0]), n)]
			for i := range pages {
				pages[i] &^= 0xfff // the low bits are protection flags
			}
			sort.Slice(pages, func(i, j int) bool { return pages[i] < pages[j] })
			return pages
		}
		if int(buf[0]) <= n {
			return nil
		}
		n = int(buf[0]) + 4096 // it may grow in between
	}
	return nil
}

func readRegions(pid int) []Region {
	h, err := windows.OpenProcess(windows.PROCESS_QUERY_INFORMATION|windows.PROCESS_VM_READ, false, uint32(pid))
	if err != nil {
		return nil
	}
	defer windows.CloseHandle(h)
	pages := workingSet(h)
	if pages == nil {
		return nil
	}
	const writable = windows.PAGE_READWRITE | windows.PAGE_WRITECOPY | windows.PAGE_EXECUTE_READWRITE | windows.PAGE_EXECUTE_WRITECOPY
	const memMapped, memImage = 0x40000, 0x1000000
	var out []Region
	var m windows.MemoryBasicInformation
	for at := uintptr(0); windows.VirtualQueryEx(h, at, &m, unsafe.Sizeof(m)) == nil; {
		end := m.BaseAddress + m.RegionSize
		if end <= at {
			break
		}
		at = end
		if m.State != windows.MEM_COMMIT || m.Protect&writable == 0 {
			continue
		}
		i := sort.Search(len(pages), func(i int) bool { return pages[i] >= m.BaseAddress })
		j := sort.Search(len(pages), func(i int) bool { return pages[i] >= end })
		name := "anon"
		switch m.Type {
		case memMapped:
			name = "mapped"
		case memImage:
			name = "image"
		}
		out = append(out, Region{Start: uint64(m.BaseAddress), End: uint64(end), Name: name, RSS: int64(j-i) * 4096})
	}
	return out
}
