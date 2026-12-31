# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.3.3] - 2026-12-31

### Added

- `aiset-init --list` shows registered teams and folders. `aiset-init --forget TEAM` removes a registration and its generated launcher without changing the workspace (#16).
- `aiset run` reads numbered acceptance criteria from an issue with the full `extract_ac`: `AC-<n>:` lines, an "Acceptance criteria" section, or `- [ ]` task lists, in that order; code fences and HTML comments are skipped (#114).
- `aiset-floor`, a terminal view written in Go (`tui/`), for Linux, macOS and Windows: every running agent, who assigned its work and each command with its output, plus a workspace view with a desk per agent, the hand-overs between agents, and the machine's CPU, memory and GPU. English, with Turkish on `t`. `pipx install aiset-cli` (or pip) installs the command too, with no Go needed, on Windows, Linux and macOS 13 or newer (64-bit Intel/AMD and ARM). Other systems get the package without it.
- `aiset skills`: per-agent skills and connectors (MCP servers), managed by the PM as the project grows. `aiset skills` shows the assignments with why and their token cost; `inventory` lists the installed skills (with token sizes) and MCP servers; `search <words>` finds marketplace plugins; `add <agent> --skill/--mcp … --why …` and `remove` write roster.json and the agent file (`Skill` and `mcp__<server>` in its `tools:` line, plus a section naming what it may use and why). `Skill` and `mcp__*` entries you added to an agent file by hand stay; `tools:` may also be a YAML list. Assignments are per project; the skill library is the machine's. Changes apply from the next session, since Claude Code reads agent files when a session starts. The PM template has a "Skills and connectors" section: at session start it reviews the table, proposes changes in a table (what, why now, token cost) and, when nothing installed fits, asks before installing a plugin.
- `aiset usage [--days N] [--top N] [--json] [--workspace W]` shows where the team's tokens went: cost by agent and model, the most expensive runs (with turns and peak context) and tasks, and what to change (runs past the context budget, Opus on reading and checking, long lead sessions, agents with no pinned model). It reads the same transcripts as the office and changes nothing.
- Context budget: the nudge hook notes, once at the roster's `contextBudget` (default 150k tokens per turn) and again at twice that, that the agent should write its handoff and finish (the PM: update the board and suggest a fresh session). The office marks desks over the budget with ⚠ ctx.
- `aiset-init --default-models` gives every member without a model its role's default.

### Changed

- New rosters pin a model per role: engineers `sonnet`, QA and the integration checker `haiku`; the PM keeps its session's model. Re-running `aiset-init` changes no existing member's model; it says which agents have none.
- The nudge hook now runs for every tool and in the PM's file too. It blocks a whole-file read (Read without offset/limit, or a lone `cat`) of a file over the roster's `readCap` (default 32 KB) and any whole read of Claude Code session transcripts, with a reason that names the cheaper way (`teammap outline`, the brief's index, offset/limit, the handoff file). `"readCap": 0` / `"contextBudget": 0` turn those parts off.
- Agent templates: the PM always passes a model for unpinned agents (`opus` only with a reason, never for reading), runs agents in the foreground instead of polling, reads handoffs instead of transcripts, keeps board files short and starts each task in a fresh session. Engineers, QA and the integration checker keep handoffs under ~40 lines, don't wait in `sleep`/`until` loops, and wrap up when the context note comes.
- The office and the Brain share one parsed copy of each transcript. Project folders of other workspaces are skipped before their file times and subagents are read. Transcripts older than both time windows are dropped from memory; a session stays while one of its subagents is newer (#33).

### Security

- `aiset skills add` rejects skill and connector names, and `--why` text, that could add keys to an agent file's YAML frontmatter (newlines, control characters, quotes, backslashes) or break the section aiset writes there (`<!--`, `-->`); syncing skips such entries already in `roster.json`. `add` and `remove` need `--workspace` when no workspace is found instead of using the most recent one.

### Fixed

- A transcript file rewritten shorter is read again from the start; before, the office kept its old activity and tokens and missed the new lines (#33).
- A transcript whose last line is 768 KiB or longer no longer adds its file touches to the Brain's counts again on every refresh, and that line shows up in the office (#148).
- Settings saves names, roles, duties, the team name and the PM command as you type them, without the whitespace around them, or refuses them and says which character or limit is the problem. Characters like `\` and `·` used to be removed, runs of spaces collapsed and long text cut, while the page said "Saved" (#25).
- The office shows the PM command, and every page the team name, as stored. Quotes, backslashes, backticks and angle brackets used to be left out (#25).
- Settings errors name the agent they are about (#25).
- "Custom model id…" with an empty box no longer saves the agent as Default; the save is refused until you type an id or choose another model (#25).
- Renaming an agent whose name contains `, the ` no longer leaves part of the old name in its file, and `{{...}}` in a name, role, duty or team name is plain text to `aiset-init` (#25).
- Architecture view: a monorepo's root compose, `.env.example`, GitHub Actions and GitLab CI files are read. Each compose service counts for the folder it builds, so its links, infrastructure and Docker Compose deploy show up on that service (#30).
- Architecture view: a URL in a compose file, a Kubernetes manifest or an `.env.example` links to the service its host names. Nothing else of the value is kept. Eureka, CORS, redirect and callback settings are not calls and give no link (#30).
- Architecture view: Kubernetes hosts such as `orders.default.svc.cluster.local` are recognized as the service `orders` (#30).
- Architecture view: a `package.json` in a subfolder no longer turns a backend into a frontend when the service's code is mainly Python, Java, Go or the like, or when the only manifest in its root names a backend framework. The same goes for a Node server whose root `package.json` has a server framework in its `dependencies` and no web one (#30).
- Architecture view: a file or folder name that is not valid UTF-8, such as an old Latin-1 one on Linux, no longer stops the map or its Mermaid text (#152).
- Architecture view: the `*.txt` files under `requirements/` are read, and `-r` includes are followed. A constraints file installs nothing: `-c` is not followed, a file or folder under `requirements/` with "constraint" in its name is skipped, and a `requirements-constraints.txt` is no longer read either (#30).
- The office changes only what is new when it refreshes. The side panels and the open drawer used to be rebuilt on every refresh, which cleared selected text, dropped the keyboard focus and lost some clicks. The Brain's live list was rebuilt the same way (#26).
- Opening one agent right after another shows the second one, also when the first one's answer comes last (#26).
- Two sessions or helper agents changing places no longer redraw the whole isometric floor (#26).
- The office and the Brain start a refresh only after the one before it has finished, and a hidden tab waits until you return to it (#26).

## [0.3.2] - 2026-12-04

### Added

- Several offices can run at once, one per workspace: the first `aiset` takes port 8765, the next the first free port after it, and `aiset --list` shows every running office with its team, workspace and URL. Starting `aiset` for a workspace that already has an office opens it instead of a second copy; an explicit `--port` is used as given (#134).
- `<team>-pm` launchers put the team name in the terminal tab title and set `CLAUDE_CODE_DISABLE_TERMINAL_TITLE=1`; re-run `aiset-init <folder> --team <team>` to refresh a launcher made by an older aiset (#134).

### Changed

- The `aiset run` draft PR preview and body show the task's estimated API cost, tokens, total runs and the agents that ran (#117).

### Fixed

- `aiset run` normalizes issue titles to safe ASCII board slugs and valid Git branch names, folding letters that do not decompose (`ı`, `ß`, `ø`, `æ`, `đ`) (#120).

## [0.3.1] - 2026-11-20

### Changed

- `aiset run` reveals hidden characters in the issue text as `<U+XXXX>` (zero-width, bidi, tag and other control or format characters), counts HTML comments, and gate 1 warns about them (#112, #136).

## [0.3.0] - 2026-11-13

### Fixed

- Starting the office on a busy or unavailable port now prints a concise message with a `--port 0` hint instead of a traceback (#125).
- Research tools: `teammap failures` detects parametrized pytest IDs containing spaces and hyphens in the short summary (#122).
- Research tools: `teammap failures` builds the full `module.Class.method` test name from Python 3.9/3.10 unittest output (#123).
- Architecture view: pyproject dependencies with extras (e.g. `fastapi[standard]`) are recognized and mapped to their framework and kind (#126).

### Added

- Architecture view: Go services. Web frameworks (Gin, Echo, Chi, Fiber, Gorilla Mux, Iris) and databases, Redis, RabbitMQ and Kafka clients are read from the direct requirements in `go.mod`, for any major version (#17).
- `teammap outline <file>` prints indexed imports, symbol signatures, line ranges, sizes and routes; the long-read nudge points agents to it.
- `AISET_CLAUDE_HOME` selects an alternate Claude Code data root for transcripts and, without a workspace, the team and agents folders.
- `aiset run <issue>` (preview) works a GitHub issue with the team and opens a draft pull request after you approve it. It fetches the issue with `gh`, writes a board with an untrusted `issue.md` snapshot and numbered acceptance criteria, asks you to confirm them (gate 1), creates a branch and starts the PM in your terminal. When the PM is done, it shows where `origin` really pushes, the session's own commits, the files and diffstat since gate 1, any git config or hook changes since then, and the PR description, and only on your `y` commits, pushes (git hooks off) and runs `gh pr create --draft` (gate 2). Session commits that touch `.claude/` or carry an AI trailer are refused. `--dry-run`, `--resume`, `--fresh` and `--publish` cover previewing, interrupted sessions and publishing later. Agents in the session can't push or write to GitHub: deny rules and a session-only PreToolUse hook block it, subagents included. Several parts are simple stubs for now (acceptance criteria from task lists only, no hidden-character warnings, no snapshot size limits, a dollars-only cost line); see the user guide.
- `teammap run -- <command>` runs a test command from the current directory, captures stdout and stderr together, saves the full output under `graph/research/runs/`, and prints parsed test counts, grouped failures with log line ranges, or the last 30 lines when a command fails without parseable failures. It streams output to disk, handles interruption, and returns shell-style exit codes.

### Changed

- Agent templates: the PM triages QA and integration-check findings against the task's scope (in scope, another owner, later, changes the scope), logs one line per finding, keeps `## Out of scope` and `## Follow-ups` in `brief.md`, asks you when work crosses the split, and stops after two verify rounds; engineers mark deviations that cross scope (#110).
- User guide: the `aiset run` section states the Claude Code version `onFailure: "block"` was checked with (2.1.312) and lists the known limits of the tripwire (#121).
- `aiset run` accepts `#123`, `owner/name#123` and github.com issue URLs with optional HTTPS scheme, `www.`, trailing slash, query parameters and fragments; explicit repositories override the default (#119).
- `teammap arch path` and `teammap arch impact` print usage and exit with status 2 when required arguments are missing (#124).
- The `aiset` command is now `aiset.cli:main`: `aiset run …` goes to the new command and everything else starts the office as before. Reinstall (`pip install -e .` or `pipx reinstall aiset-cli`) to pick up the new entry point.
- Agent templates: the PM writes acceptance criteria as `AC-1`, `AC-2`, … (#58); engineers and QA report one `AC-n:` line per criterion and label claims `[V]` verified, `[S]` assumed, `[?]` open (#61). The PM has a short section on working an issue for `aiset run`.
- The tester and engineer templates use `teammap run`, and the nudge hook recommends it when a known test runner is piped into `tail` or `head`.

## [0.2.0] - 2026-10-28

### Added

- `aiset --version`, `aiset-init --version` and `teammap --version` print the package version without initializing a workspace.
- Engineers, QA and the integration checker get a PreToolUse hook (`nudge.py`) that suggests the matching `teammap` command when they grep for a symbol or route, or read a long source file whole. It never blocks a call, makes each suggestion once per session, and runs only while those agents work. `aiset-init --no-nudge` leaves it out. The task detail counts each agent's `teammap` calls (🗺️) next to its reads and searches.

### Changed

- `teammap code` and `teammap symbol` now list cross-file candidates (exit 3), accept `--path` to select a file, show same-name alternatives for qualified matches, and return exit 4 when no symbol matches.

### Security

- Hand-edited `roster.json` values can no longer inject markup into the office. A role starting with `<` was inserted into the isometric nameplate as raw HTML, and member and helper colours went into `style` attributes unchecked. Roles are now always escaped, and colours that aren't `#hex` fall back to grey when the roster is loaded.
- The office now refuses read requests whose `Host` isn't its own address. Before, only writes were checked, so a web page using DNS rebinding could read the dashboard's data, including transcript excerpts.
- Task ids in `/api/board` and `/api/task` must be plain task names. `..` previously resolved to the team folder.

### Fixed

- Cost uses each older model's own price (Opus 4.6–4.8, Sonnet 4.6, Haiku 4.5) instead of falling back to the current generation's, which put Haiku 4.5 about ten times too low. Haiku 5.5 prompts over 100K tokens use the long-prompt rate.
- The office no longer prints a traceback when the browser closes a request before the reply is written (a reload, leaving the page or closing the tab while `/api/brain` is still building). Windows reported it as `ConnectionAbortedError` (WinError 10053), Linux and macOS as `BrokenPipeError`.
- Team files, workspace registries, launchers and briefs use atomic replacement, so failed writes no longer leave them truncated.
- Brain now consumes a `#live=` link after it follows the agent, so toggling follow off or panning the graph is not undone by the next live refresh.
- The Brain reads code graphs and indexes for a single-repository unit named `.`.
- `teammap` expands `api_route` decorators into their declared HTTP methods (GET when omitted), deduplicates method names, records unreadable methods as unknown, and refreshes older cached indexes. Failure reports keep indexed project `internal/` frames while excluding older Node runtime frames. Unknown `--repo` names and invalid or missing numeric option values now produce a usage error (exit 2) before indexing.
- `aiset-init` supports single-package repositories whose manifest is at the root, with one root engineer and root-relative checks when no service subfolders are found. Member ids are allocated uniquely (`root`, then `root-2`, ...; a service folder named like `pm` or `tester` no longer overwrites that agent), and the root engineer is scoped once service folders appear.
- Malformed input and invalid request shapes no longer crash the office server handler: non-object bodies and malformed roster/member edits on `/api/settings` return a clean 400 response, non-float `since` query parameters on `/api/brain/live` fall back to 1800, and `Content-Length` is clamped to prevent negative-length blocking reads. Invalid roster shapes without members or valid agent records are rejected in `reload_roster` while preserving the last good roster.
- A team file that isn't UTF-8 (PowerShell 5.1 writes the ANSI codepage by default) no longer breaks the office: Markdown and text files are read with a replacement character for the bad bytes, and a name sync keeps them as they were. JSON files saved with a UTF-8 BOM (`roster.json`, `settings.json`, the workspace registry, a repo's `package.json`) load as usual instead of failing or silently falling back to defaults.
- Architecture scans use forward-slash repository paths on Windows, so workflow files and DAG folders are detected and test files stay out of infrastructure evidence. `teammap` preserves non-ASCII Git filenames, and `teammap file` resolves importers through the same Python/TypeScript resolver as the code graph, including tsconfig aliases.
- Sessions are matched to their workspace the way Claude Code names project folders. `slug()` lowercased before replacing, and `"İ".lower()` is two characters, so a workspace under a non-ASCII path (or one with an emoji in it) never matched and the office showed no sessions at all. Sibling folders no longer leak in either: with workspace `C:\work\app`, sessions from `C:\work\apples` and `C:\work\app2` used to appear on the floor and in the token and cost totals.
- The office footer now suggests the `<team>-pm` launcher when `aiset-init` writes it and the command is on `PATH`; `--no-launcher` and unavailable launchers keep the roster's existing PM command, and so does a `pmCommand` you edited in Settings.
- Code-scanning findings: explicit returns, documented intentional `except` blocks, unused variables in the dashboard, and a `Map` for the route cache. The `<team>-pm` launcher is now made executable for its owner only.
- In a monorepo, a root package with a manifest keeps an owner when subfolders have manifests too: the root unit (`.`) is scanned alongside the service folders instead of only when no service folder was found, and the root engineer's duty notes the service folders belong to their own engineers (omitted when the same engineer owns the root and all service folders, `--group stack`), and the root unit's code index leaves the service folders out, so `teammap` and research list each file under exactly one unit. The init header and automatic stack grouping count service folders separately from the root unit (a root-only repository still shows one service).

## [0.1.0] - 2026-10-18

### Added

- First public release, on PyPI as `aiset-cli`.
- `aiset-init`: scans a folder of repositories or a monorepo, detects each stack, and generates a team in `<folder>/.claude/`: a PM, one engineer per repo or stack, a QA engineer and an integration checker, with knowledge brief stubs.
- `<team>-pm` launcher, written by `aiset-init`, that starts the PM from any folder (`.cmd` on Windows).
- Workspace registry (`~/.aiset/workspaces.json`): the office finds the most recent team when started outside a workspace, and `aiset --workspace` accepts a team name.
- The office (`aiset`), a local dashboard:
  - **Office**: live view of agents, assignments, task boards, models, tokens and estimated cost.
  - **Brain**: graph of agents, briefs, episodes, files, endpoints, models and API calls, with live trails.
  - **Architecture**: services and infrastructure read from code and config, with evidence and a Mermaid export.
  - **Settings**: names, roles, duties, colours and the model per agent.
- `teammap`: code map and research commands (`endpoint`, `symbol`, `model`, `arch`, `impact`, `relevant`, `failures`) for Python and TypeScript repositories.
- Research evaluation scripts in `eval/`.
- CI on Linux, Windows and macOS for Python 3.9 to 3.13, lint, package build checks and CodeQL.

[Unreleased]: https://github.com/JamshidS/aiset/compare/v0.3.3...HEAD
[0.3.3]: https://github.com/JamshidS/aiset/compare/v0.3.2...v0.3.3
[0.3.2]: https://github.com/JamshidS/aiset/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/JamshidS/aiset/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/JamshidS/aiset/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/JamshidS/aiset/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/JamshidS/aiset/releases/tag/v0.1.0
