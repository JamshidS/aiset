# aiset-floor

A live terminal view of every Claude Code agent on this machine: who is running, who assigned the work,
what each agent is doing right now, and every command with its full input and output.

![The workspace view: a desk per agent, their hand-overs and the machine](../docs/media/floor-workspace.png)

![The list view: agents on the left, the selected one in detail](../docs/media/floor-agents.png)

The screenshots show invented data.

```sh
pipx install aiset-cli   # or: pip install aiset-cli
aiset-floor              # the interface (press ? for keys)
aiset-floor --once       # print the current state and exit
aiset-floor --hours 48   # look further back for closed sessions
```

It comes with the package on Windows, Linux and macOS 13 or newer (64-bit Intel/AMD and ARM), so you don't need Go.

Press `o` for the **workspace view**: a desk per agent (current work, process, CPU core, real memory addresses),
the hand-overs between agents (assignments, messages, reports, files one wrote and another read), and the
machine itself (cores, RAM, GPU, network, disk). Subagents run inside their session's process, so without a
shell command of their own they show that shared process.

What the workspace view can read differs per system:

| | Linux | macOS | Windows |
|---|---|---|---|
| Processes, CPU use, RAM, memory addresses | yes | yes | yes |
| Load per core, RAM, swap, network, disk | yes | yes | yes |
| Core a process runs on, temperature, clock speed | yes | no | no |
| Load average | yes | yes | no |
| GPU | NVIDIA; Intel clock | use and memory | NVIDIA |

On Windows, use a terminal with colour support, such as Windows Terminal.

The interface is in English; press `t` for Turkish and again for English. The choice is kept in `~/.aiset/floor-lang`.

`x` hides the selected session or hand-over from the display and `X` shows everything again
(`~/.aiset/floor-hidden`); the logs are kept.

It never changes your sessions or projects, and doesn't need the aiset office to be running. It reads:

- `~/.aiset/workspaces.json` and each workspace's `.claude/team/roster.json`: team and agent names, roles, colours
  (if `AISET_HOME` is set, that folder is used instead of `~/.aiset`, also for the files above)
- `~/.claude/projects/**/*.jsonl`: assignments, tool calls, results, tokens (only appended bytes are re-read)
- `~/.claude/sessions/*.json`: which sessions are open, busy or waiting for you
- the operating system: processes, matched to the agent whose command started them, and hardware counters
  (`/proc` and `/sys` on Linux, `ps` and `ioreg` on macOS, system calls on macOS and Windows)
- `nvidia-smi`, if installed: the GPU; a sleeping laptop GPU is not woken

Costs are estimates. The price table in `transcript.go` mirrors `src/aiset/core.py`; a model missing from it
is priced as the newest known model of its family. Commands and outputs are shown unredacted.

## Build from source

If `aiset-floor` is missing after installing, there is no prebuilt program for your system (or you installed from a
clone). With [Go](https://go.dev/dl/), from a clone of this repository:

```sh
cd tui
go build -o aiset-floor .        # Linux, macOS
go build -o aiset-floor.exe .    # Windows
```

Move it to a folder on your `PATH`. Delete that copy if you later install a package that includes `aiset-floor`:
it isn't updated with the package, and pipx doesn't replace a file it didn't create.
