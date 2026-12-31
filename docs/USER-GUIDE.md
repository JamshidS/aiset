# Aiset user guide

[Back to README](../README.md)

Detailed setup, office views, research tools, and settings.

## Install

Python 3.9+. The Python package has no third-party runtime dependencies. Repository discovery uses Git; TypeScript indexing also requires Node.js and a TypeScript installation. Creating and running agent sessions requires Claude Code. From this folder:

```sh
pipx install aiset-cli    # adds the commands aiset, aiset-init, teammap and aiset-floor (from a clone: pip install -e ., without aiset-floor)
```

Check which version is installed with `aiset --version` (also `aiset-init --version`, `teammap --version`); it doesn't start the office or touch a workspace.

Without installing, run the files directly: `python src/aiset/server.py`, `python src/aiset/cli.py run <issue>`, `python src/aiset/teammap.py`, `python src/aiset/init_team.py`. Tests: `python -m unittest discover -s tests`.

The `Makefile` wraps the usual commands (`make` lists them): `make test`, `make check`, `make install`, `make office WS=~/work/shop`, `make init WS=… TEAM=…`, `make index WS=…`, `make impact WS=… Q='/items/{item_id} GET'`, `make relevant WS=… Q="…"`, `make failures WS=… Q=<log>`, `make eval WS=…`, `make eval-agent WS=… RUNS=3` (spends tokens), `make clean`.

Layout: the package is `src/aiset/` (code, `static/`, `templates/`, the sample `roster.json`, `teammap_ts.js`); `tests/` and `docs/` sit next to it.

## Use it on any project

Point it at a folder of git repositories (Windows, macOS or Linux):

```sh
aiset-init ~/work/example-project --team example-project  # scan repos, write the team into <folder>/.claude
example-project-pm                                        # talk to the PM, from any folder; first ask: "build the knowledge briefs"
aiset --workspace example-project                         # the office for that team (team name or folder)
```

`aiset-init` also records the team in `~/.aiset/workspaces.json` (`AISET_HOME` moves it) and writes a `<team>-pm` launcher next to its own command (`<team>-pm.cmd` on Windows, so PowerShell's script policy doesn't block it). The launcher runs `claude --agent pm` in the workspace and passes on extra arguments, e.g. `example-project-pm --model sonnet`. When the launcher is on `PATH`, the office footer suggests its command. If it is unavailable or you pass `--no-launcher`, the existing `pmCommand` stays in the roster. The office picks its team in this order: `--workspace` (folder or team name), the workspace you're in, then the team `aiset-init` set up most recently; it prints which one it chose.

Use `aiset-init --list` to see registered teams with a roster and their folders, newest first. Use `aiset --list` to see running offices.

Run `aiset-init --forget "Example Project"` from any folder to remove that registration. You can also use the launcher slug, `example-project`. The command leaves the workspace and its `.claude/` files alone. It removes the launcher only if it carries the `aiset launcher` marker and no other registration shares the slug. If the name matches multiple teams, nothing changes.

`init_team.py` makes one engineer per repo (stack detected from `package.json`, `requirements.txt`/`pyproject.toml`, Gradle/Maven, `go.mod`; compose/nginx-only repos get a DevOps engineer), plus the PM, QA engineer and integration checker. Everything lives in the workspace, so several teams can coexist:

- `<folder>/.claude/agents/*.md`: project agents, rendered from `src/aiset/templates/`. Claude Code loads them for sessions started in the folder.
- `<folder>/.claude/team/`: `roster.json`, `knowledge/`, `tasks/`, `episodes/`, `graph/`.

**Monorepos** work too: when the folder is itself one git repository, every top-level folder with a build file (`pom.xml`, `package.json`, `requirements.txt`, `Dockerfile`…) is a service. Above 12 services (or with `--group stack`) the team gets one engineer per stack (Java, Node.js, Python, frontend) instead of one per service, and the DevOps engineer owns the root CI and build files. A monorepo's `.claude/` is added to `.git/info/exclude`, so the team stays on your machine; `--share` lets git see it.

A repository whose root has a manifest gets a root unit (`root`, checks run at the repository root) — the only unit in a single-package repository, alongside the service units in a monorepo. When service folders exist, the root engineer is told the service folders belong to their own engineers (unless one engineer owns the root and all service folders, `--group stack`); member ids stay unique (a service called `root`, `pm` or `tester` gets `root-2`, `pm-2`, ...).

Edit names, roles and duties in `<folder>/.claude/team/roster.json` and run `init_team.py` again: new repos are added, your names are kept, and agent files are re-rendered (except the ones where you deleted the "generated" marker line). `teammap` finds the workspace from the current directory; it parses TypeScript with the repo's own `typescript`, or with aiset's (`npm install --no-save typescript` in this folder) before the frontends have `node_modules`.

Without a workspace (no `--workspace`, not inside one, and for the office: no team set up with `aiset-init`), everything below works as before: `~/.claude/agents`, `~/.claude/team`, the checkout root as the code root (the package directory in a non-editable installation) and the package's `src/aiset/roster.json`.

`AISET_WORKSPACE` (or the older `AGENT_OFFICE_WORKSPACE`) selects a workspace by folder path. `AISET_CLAUDE_HOME` moves the Claude Code data root from `~/.claude`: the office reads transcripts from `<AISET_CLAUDE_HOME>/projects`, and without a workspace its team and agents come from that root's `team` and `agents` folders. A selected workspace keeps its own `.claude/team` and `.claude/agents` paths. Set the variable before starting aiset, for example `AISET_CLAUDE_HOME=~/demo-claude aiset` in a POSIX shell or `$env:AISET_CLAUDE_HOME = "$HOME/demo-claude"; aiset` in PowerShell. An unset or empty value retains the default paths; `~` is expanded and relative paths are resolved from the launch directory. This is useful for demos or tests that should read synthetic transcripts instead of your real sessions.

## Use the example team

The bundled roster is a sample team with no repositories assigned. Set each engineer's `repos` list to your repository folder names, or run `init_team.py` for your workspace to generate a team from its repositories. The roster defines the office display; use `init_team.py` to create agent files.

```sh
claude --agent pm          # talk to the PM (a Claude Code session in the application folder)
aiset               # open the office in your browser (http://127.0.0.1:8765)
```

Tell the PM what you need. The PM clarifies the request with you, writes acceptance criteria, and assigns the work. Engineers report back, the QA engineer tests the changes, the integration checker checks the other services, and the PM validates the result before reporting to you. Nothing is committed unless you ask.

| Agent id | Name (from roster.json) | Role | Knowledge brief |
|---|---|---|---|
| `pm` | Deniz | Project Manager: your contact, plans and validates | (reads all briefs) |
| `backend` | Emre | Backend engineering | `backend.md` |
| `frontend` | Selin | Frontend engineering | `frontend.md` |
| `platform` | Arda | Platform engineering | `platform.md` |
| `tester` | Derya | QA: tests, lint, type-check | (uses service briefs) |
| `integration-checker` | Ece | cross-service contracts | `cross-service.md` |
| `devops` | Bora | CI/CD, deployment, observability | `devops.md` |
| `security` | Can | Authentication, authorization, security | `security.md` |
| `research` | Ada | Research and technical exploration | `research.md` |

- Agent definitions live in `~/.claude/agents/*.md`. Edit them there or with `/agents`.
- Knowledge briefs live in `~/.claude/team/knowledge/`. Agents add to their own brief under `## Field notes`. To regenerate a brief, ask your PM, for example "refresh Emre's knowledge".
- You can also use any agent from a normal Claude session, for example "ask Emre why …".

## Work a GitHub issue (`aiset run`, preview)

`aiset run` takes a GitHub issue through the team and opens a **draft** pull request, but only after you approve it. Run it inside a workspace set up with `aiset-init`, with the [GitHub CLI](https://cli.github.com) installed and logged in (`gh auth login`):

```sh
aiset run 123 --dry-run      # show the issue, the acceptance criteria, the branch and the claude command; change nothing
aiset run 123                # --repo OWNER/NAME when the workspace has several repos
aiset run "#123"             # quote the hash form for your shell
aiset run "owner/name#123"   # explicit repository overrides --repo or the workspace default
aiset run "https://github.com/owner/name/issues/123?tab=comments#issuecomment-456"
aiset run github.com/owner/name/issues/123/
aiset run 123 --resume       # continue the last session on the issue's board
aiset run 123 --publish      # go straight to the approval step for an existing board
```

Issue numbers must be positive. `123` and `#123` use `--repo OWNER/NAME` or the workspace repository; `owner/name#123` and URLs name their own repository. URLs accept HTTPS or no scheme, optional `www.`, a trailing slash, query parameters and fragments. Only `github.com` issue URLs are supported; pull request URLs are rejected.

The gate hook is registered with `"onFailure": "block"`, so a hook that crashes or times out blocks the tool call instead of letting it through. This was checked with Claude Code 2.1.312; no minimum version has been determined, and an older Claude Code may ignore the setting and let the call through when the hook fails. `aiset run` doesn't check the version.

If `aiset run` opens the office instead (an older `aiset` earlier on `PATH`), `python -m aiset.run 123` runs the same command.

1. It reads the issue with `gh` and shows its acceptance criteria. **Gate 1:** you confirm them (`y`), edit them (`e`) or stop (`N`). Nothing is written before that.
2. It opens a board `.claude/team/tasks/<date>-issue-123-<slug>/` (`issue.md`, `brief.md` with `AC-1..n`, `run.json`), creates the branch `aiset/issue-123-<slug>` in your checkout (the working tree must be clean), and starts the PM in this terminal. You answer permission prompts and questions as usual, and the office shows the run.
3. When the work is verified, the PM writes `summary.md` and asks you to type `/exit`.
4. **Gate 2:** you see every URL `origin` really pushes to (each must be the issue's repo on github.com), the base branch, the commits the session made since gate 1, the files and diffstat since gate 1, any earlier commits the push would also send (marked, with a separate question, when they touch `.claude/` or carry an AI trailer), a loud flag on new or changed files under `.github/`, and `pr.md`, the PR description with the criteria, the tester's checks, the open assumptions and the cost. Commits from the session that touch `.claude/` or carry an AI trailer (`Co-Authored-By` ...) are refused; other session commits need their own `y`. If git config that can redirect a push or run code (remotes, `url.*.insteadOf`, aliases, `core.hooksPath`, filters ...) or a hook changed since gate 1, you get a loud warning and a separate question. `d` shows the diff, new files included. Only on `y` does `aiset run` commit (no AI trailer), push the branch and run `gh pr create --draft`, with git hooks turned off for its own commit and push. On `N` nothing is committed or pushed; publish later with `--publish`.

The **Cost** section in the gate 2 preview and draft PR body is one line: the task's estimated cost at API list prices, a compact token count, the total runs, and the agents that ran (with a run count when an agent ran more than once). If no usage is available, it says cost is not available. If tokens are available but prices are unknown, it reports the cost as unknown. A positive estimate below one cent appears as `<$0.01`.

The issue is text written by outsiders. Agents get it only as `issue.md`, marked as data, never in their prompt. The session can't push or write to GitHub: deny rules and a hook (`src/aiset/run/gate.py`, passed with `--settings` for this session only, subagents included) block `git push` (and its aliases and wrappers), `gh issue`, `gh pr` writes, `gh api` writes, and edits inside `.git/` (hooks, config). It is a tripwire, not a sandbox: what it can't catch is listed in `gate.py`, and gate 2 checks the result anyway. Text from the issue and the agents is defused in the PR description, so `@mentions` don't ping and `fixes #9` closes nothing.

Known limits of the tripwire (accepted because gate 2 shows you the commits, config and hook changes and the push URL, and runs its own git with hooks off):

- `cd X && git <alias>`: alias lookups run in the hook's own folder and with `git -C`, so an alias defined in another repo, or set through `--git-dir`, `GIT_DIR` or `GIT_CONFIG_*`, is looked up in the wrong config.
- The git config and hook snapshot in `run.json` sits on the board, so an agent can recompute it after changing config or hooks, and gate 2 won't see the change.
- The "already committed by aiset run" check can be forged: an agent can make a commit with gate 2's own message and put its sha in `run.json`. Such a commit is still checked for `.claude/` files and AI trailers.

This is a first version. Gate 1 warns about hidden characters in the issue (zero-width, bidi and other invisible characters, shown as `<U+XXXX>`) and about HTML comments.

Several parts are deliberately simple stubs that contributors are replacing: today the criteria are read only from `- [ ]` task lists, and the snapshot has no size limits. Not in this version: headless or CI runs, a budget limit, changes across several repos, worktrees, GitHub Enterprise hosts.

## The office

The floor is drawn isometrically by default (rooms, desks, seated bots, a whiteboard with the open task boards); **Classic** in the top-right corner switches to the flat card layout. Hover a desk for its details. In a hidden browser tab the office and the Brain stop refreshing until you return to the tab.

- **Desks** show each team member as an animated bot. The animation and colour show the state:
  - working: typing
  - thinking: thought bubble
  - needs you: waving, and a red banner appears at the top
  - done: coffee
  - idle: asleep
- **Speech bubbles** show what the agent is doing right now.
- **Desk cards** show the agent's current task and who assigned it.
- **Assignment lines** run from the PM to each agent with a running task.
- **Tasks** (side panel) lists the PM's tasks with the tokens and estimated cost all agents spent on each: total, a bar split by agent, and each agent's share. Click one for the breakdown by agent, every run (click a run to open that agent), and the board (brief, contract, handoffs, log) and episode. Open `/#tab=boards` to land on it.
  - A task is named by its board (`.claude/team/tasks/<id>/`) or its episode (`.claude/team/episodes/<id>.md`). A subagent belongs to the task in its `BOARD:` or `TASK:` line, or else to the task the PM was on when it assigned it. The PM's own turns go to the task it is on: the one its latest assignment or board/episode write named. Turns after a task closes (its episode is written) go to the next task the PM names, so the clarifying questions for a new request count toward it. Work with no board or episode yet shows as **open** while the session is active, and as **untracked** afterwards.
  - Tokens come from the last `--brain-days` of transcripts, not just the `--hours` window, so a long-running task's total is complete.
  - **Routes** (the drawer's second tab) shows where each agent went on the task: one line per run (files, reads, edits, searches, tests, DB queries, assignments, time), a **files × agents** grid (filled dot = edited, ring = read, dashed = searched; files more than one agent opened are highlighted; filter by repo), and each run's step-by-step route with consecutive repeats folded (`×n`). Click a file in the grid to trace only the steps that touched it. Steps are read from the whole transcript when you open the tab, including files read or searched through Bash (`cat`, `sed -n`, `grep`, `rg`, `find`…, following `cd` and `VAR=…`). The PM's steps are limited to its turns on this task. Open `/#open=task:<id>&view=routes` to land on it. Each task card has **🧭 Agent routes** (this tab) and **🧠 Map**.
  - **Map** opens `/brain#task=<id>`: the Brain shows only the places the task's agents went (files, brief sections, endpoints, models) and draws each agent's route over them in its colour. The agent opened in the side panel stands out; the others fade. Each step is listed with its time; click one to select its node. `exit` goes back to the live view.
- **Task board** groups assignments into: needs clarification, in progress, failed review, and done. It's built from the agents' reports (`STATUS:` lines).
- **Live feed** lists every tool call and message across the team.
- **Clicking a desk** opens the agent's knowledge brief status, assignment, report, and activity timeline.

- **Tokens and models**: each desk, task card and drawer shows the model (opus/sonnet/haiku) and the tokens used (fresh input, cache write, cache read, output) plus the current context size. Next to the tokens is an estimated cost at Anthropic list prices (`PRICES` in `core.py`); cache writes are priced by their TTL, since subagents write a 5 minute cache and lead sessions a 1 hour one. Most of a task's cost is usually cache writes, not the far larger cache-read token count. The top bar totals the team (the PM and the agents it assigned) and all sessions. A task card says "inherited" when the lead didn't choose a model, and shows the PM's `MODEL:` reason when it did.

## The terminal view (`aiset-floor`)

```sh
pipx install aiset-cli    # or: pip install aiset-cli
aiset-floor
```

It shows the agents of every workspace in the terminal, without the office running. It lists who is working, who assigned it, and each command with its output; `o` opens a view with a desk per agent, their hand-overs and the machine's load. Commands and outputs are shown unredacted, so take care when you share your screen. It comes with the package on Windows, Linux and macOS 13 or newer (64-bit Intel/AMD and ARM); elsewhere the command is missing and you can [build it from source](../tui/README.md#build-from-source). Keys and what each system supports are in [tui/README.md](../tui/README.md).

## The Brain (`/brain`)

A graph of what the team knows and touched, with the same items as a tree on the side:

- **Agents** own **briefs** (split into their `##`/`###` **sections**, each with a token estimate) and **repos**.
- **Files** link to the agents that read or edited them (from transcripts, `--brain-days`, default 30) and to the sections that mention them.
- **Episodes** are task summaries the PM writes to `~/.claude/team/episodes/` when a task closes (format in `~/.claude/agents/pm.md`). They link to the agents involved and the files touched.
- **Code graph**: any `~/.claude/team/graph/*.json` file (`{"nodes": [{"id", "type", "label", ...}], "edges": [{"source", "target", "type"}]}`) is merged in, so a code indexer can extend the Brain without changes here. Node ids without a `prefix:` are namespaced as `code:`; use `file:<repo>/<path>` to attach to the file nodes above.

**Live**: the panel at the top right lists running agents (and, with a longer window, recently finished ones). Each agent's last steps are drawn on the map as a trail of arrows in its colour, a small bot marks the node it is on now, and the files it has touched in this task pulse. A step is placed by what it touched: a file it read or edited, the brief section at the line it read, or the endpoint, model or file a `teammap` query asked about. "Follow" keeps the camera on an agent; open `/brain#live=<agent-id>` (or "Watch in Brain" in the office drawer) to start following one. This link is applied once, so you can turn "Follow" off or pan away without a later refresh pulling the view back.

Click a node or tree row for details and neighbours, double-click (or "Focus on this") to show only its neighbourhood, `/` to search, Esc to clear.

Options: `aiset --hours 24` (time window), `--port 9000`, `--no-browser`. Open `http://127.0.0.1:8765/#open=backend` to go straight to one agent.

If that port is in use or unavailable, aiset prints a one-line message with the address and suggests `--port 0` to choose a free port.

It reads session transcripts without modifying them. It also synchronizes agent names and writes brief indexes and graph caches. It parses the transcripts Claude Code already writes in `~/.claude/projects` (`core.py`), builds the Brain graph (`brain.py`), serves both as JSON (`server.py`), and draws them (`src/aiset/static/index.html`, `src/aiset/static/brain.html`). See the installation requirements above.

"Needs you" is detected when the PM asks you a question (AskUserQuestion). If a session's tool call has had no result for 2 minutes, the office also shows "waiting for your approval?". This is a guess, because permission prompts aren't written to the transcript.

## Architecture (`/architecture`)

What each repository in the workspace is built with and what it connects to, read statically from the code and its configuration (`archmap.py`):

- **System map** in four columns: clients (frontends), services (APIs), async work and pipelines (Celery, Airflow, workers), and data and infrastructure (databases, caches, brokers, storage, auth, monitoring, services outside the workspace). Libraries, algorithms and scripts are listed below the map; **Libraries & scripts** puts them on it.
- **Links** are coloured by kind (HTTP, database, broker, jobs, cache, auth, storage). Solid links are certain: a frontend call matched to a backend route by URL (from `teammap`), or a dependency the code uses and configures. Dashed links are inferred from names, such as `BackendServiceClient` or `BACKEND_SERVICE_URL` → `backend`; **Inferred links** hides them.
- **Big systems**: above ~16 services the cards turn into one line (name, framework, a coloured dot per component) and the services column splits in two. **Clicking a box focuses on it**: the map is laid out again with only that box and what it links to, so everything fits on one screen; click another box to move along, Esc or **Show everything** to go back (**Focus on click** turns this off). **Find a service** (or `/`) highlights matches; Enter focuses the first.
- **Click a repo** for its languages, stack, how it runs (Dockerfile, compose, Makefile, `package.json`), how it's built and deployed, the infrastructure it uses and the services it calls and is called by. Every item has its evidence (`file:line` and the line itself); links open in VS Code.
- **Confidence**: *wired* (dependency or code, plus configuration), *used* (the code uses it), *declared* (only a dependency), *inferred* (from names), *exact* (URL match, or a URL that names the service).
- **Mermaid** gives the same map as a Mermaid diagram for docs and PRs. **Rescan** reads the repositories again (otherwise the map is cached for a minute).
- Environment variables are kept by **name only**: `.env` files and `secrets/` folders are never opened, and credentials in evidence lines are masked. When a value in a compose file, a Kubernetes manifest or an `.env.example` is a URL to a service in the workspace, the map keeps the link to that service and nothing else of the value. Settings named after Eureka, CORS, an origin, a redirect or a callback are not calls and give no link. A manifest named after another service (`billing-deployment` for `billing`, or `billing` for `billing-service`) gives no link.
- **Monorepos**: the compose, `.env.example`, GitHub Actions and GitLab CI files in the root count too. A compose service belongs to the folder it builds (`build:`, `context:`, `dockerfile:`) and is wired only to the infrastructure it names in `depends_on` or an env value. An `.env.example` entry counts for the services that use its name. A GitHub Actions file counts for the folders in its `paths:` entries, `working-directory:`, a build `context:`, and a command in a `run:` step that starts with `cd`; a GitLab CI file for those in its `paths:` entries.
- Agents get the same in text, and more: `teammap arch [repo]`, `teammap arch <component>`, `teammap arch impact <service>`, `teammap arch path <a> <b>` (add `--json` for JSON). The scan is cached in `<team>/graph/index/arch.json` until a file changes, so a query takes ~0.2 s. Engineers, the integration checker and the PM are told when to use them (templates and agent files). Detectors are rules in `archmap.py` (`DETECTORS`); adding a technology is adding one rule.

## Token-saving setup (the agents use these)

- **Tool whitelists**: every agent file has a `tools:` line. Without one, an agent carries every tool, connector and skill definition (~31k tokens) on every turn; with it, it starts at ~5k.
- **Brief indexes**: `brief_index.py` writes `<name>.index.md` (sections, line ranges, token sizes) next to each knowledge brief; agents read the index and then only the sections they need. The office refreshes stale indexes on every poll while its page is visible; run `python src/aiset/brief_index.py <name>.md` after rewriting a brief.
- **Models per role**: a new roster pins engineers to `sonnet` and QA and the integration checker to `haiku`; the PM runs on its session's model and passes `model` for any agent without one (`opus` only with a reason). Re-running `aiset-init` keeps the models you have; `--default-models` fills in the missing ones. Change any of them in **Settings**.
- **Read guard and context budget**: every agent file, the PM's included, carries a `PreToolUse` hook (`nudge.py`) for every tool. It blocks a whole-file read (Read without offset/limit, or a lone `cat`) of a file over `readCap` bytes (default 32000) and any whole read of Claude Code's session transcripts; the agent gets the reason and the cheaper way (`teammap outline`, the brief's `.index.md`, offset/limit, the handoff file). When an agent's context passes `contextBudget` tokens (default 150000) and again at twice that, it gets a note to write its handoff and finish; the PM is told to bring the board up to date and suggest a fresh session. Set `"readCap"` and `"contextBudget"` in `roster.json` (0 turns a part off). The office marks desks over the budget with ⚠ ctx, and `aiset usage` shows how much of the cost came from runs past it.
- **Skills and connectors** (`aiset skills`): agents start with only their file's tools. The PM gives skills (through the Skill tool) and connectors (MCP servers) to the agents that need them and takes them back when the work moves on. An agent with any skill pays for the list of all installed skills on every turn (about 85 tokens a skill), so most agents should have none. At the start of a session the PM runs `aiset skills` (assignments, why, cost), and for a new kind of work `aiset skills inventory` (installed skills with token sizes, MCP servers); it shows you a table of proposed changes and applies them with `aiset skills add <agent> --skill <name> --why "…"` / `--mcp <server>` and `aiset skills remove`. `Skill` and `mcp__*` entries you added to an agent file's `tools:` by hand stay. When nothing installed fits, it searches with `aiset skills search <words>` and asks you, explaining what the plugin does and why it's needed, before `claude plugin install`. Assignments are stored per project in `roster.json` (`"skills"` and `"mcp"`, name → why); a change applies from the next session, because Claude Code reads agent files when a session starts. Connectors that need sign-in are authorised by you (`/mcp`).
- **teammap nudge**: the same hook. When an agent greps for a symbol or a route, or reads a long source file whole, the agent gets one line with the `teammap` command that answers it (`symbol`, `code`, `endpoint`, `file`). The call still runs; each suggestion comes once per session; plain-text searches, non-code files and repos teammap can't index are left alone. It only runs while the team's agents work, not in your own sessions. Claude Code runs hooks from agent files only in a folder you've trusted: the first `claude` (or `<team>-pm`) in the workspace asks, and a `claude -p` run doesn't count as accepting. `aiset-init --no-nudge` leaves it out (remembered as `"nudge": false` in `roster.json`). The task detail shows each agent's teammap calls (🗺️) next to its reads (📖) and searches (🔎), so you can see whether it's used.
- **Task boards**: shared memory per request (brief, contract, handoffs, log), so the PM doesn't relay between agents. Rules are in `pm.md` and each engineer's file.
- **`teammap`** (`src/aiset/teammap.py`, installed as the `teammap` command): a code map of the repositories configured in your team's roster.

  ```sh
  teammap endpoint items        # handler, request/response models, frontend callers
  teammap symbol get_item           # definition, signature, callers, callees
  teammap code list_items            # just that function's source, with line numbers (a class: header + method list)
  teammap arch backend      # stack, how it runs, infrastructure it uses, services it calls and is called by
  teammap arch rabbitmq                # who uses a component (mongodb, redis, kafka…), with env names and file:line
  teammap arch impact auth-server      # who calls it, two levels up: what a change can break
  teammap arch path api-gateway backend    # the HTTP hops from one service to another
  teammap model CreateItemRequest  # fields, endpoints, matching frontend type + field diff
  teammap file items_router
  teammap search item_status
  teammap index                        # refresh everything, print counts
  ```

  For `teammap code` and `teammap symbol`, exit 0 means results were shown, exit 3 means definitions span files, and exit 4 means no symbol matched. Use `--repo NAME` and `--path FILE` to narrow results; FILE is a repository-relative path or suffix. Substring-only matches are labeled as guesses. `teammap --help` lists these statuses, along with exit 2 for invalid usage.

  Python is parsed with `ast`, TypeScript with frontend's own `typescript` package (`teammap_ts.js`). The cache in `~/.claude/team/graph/index/` refreshes changed files on every query, and each refresh writes the Brain graph (`~/.claude/team/graph/<repo>.json`): every indexed file with the imports between them (Python modules, relative and tsconfig-alias TypeScript imports), plus endpoints, models and API calls. On the Brain page all files are in the Repositories tree; on the map, files no agent has opened are under **Code files**, off by default. Frontend calls are matched to backend routes by resolved URL; "no backend match" usually means the route doesn't exist on the current branch.

Repository-relative paths use `/` on every platform, including Windows architecture evidence. Git-tracked non-ASCII filenames are indexed. `teammap file` resolves its importers with the same Python/TypeScript resolver as the code graph, including relative imports, directory indexes and tsconfig aliases.

## Research tools (`teammap impact`, `failures`, `relevant`)

Three questions agents keep answering from scratch, with greps and reads, now take one call each. They reuse the code index, the import graph, the briefs and the episodes, run on the current code every time, and are told to the agents in their files (engineer, tester, integration checker, PM).

```sh
teammap impact /products/{product_id} PATCH   # endpoint: handler, models, consumers, direct callers, tests, episodes
teammap impact ProductService                  # function/class: definitions, callers, importers, endpoints, tests
teammap impact ProductResponse                 # model: endpoints using it, subclasses, importers, frontend mirrors, tests
teammap failures /tmp/example-api-test.log      # pytest, unittest, jest, vitest, node --test (TAP), JUnit XML
teammap relevant "product batch stock adjustment"   # files, symbols, endpoints, models, brief sections, episodes
teammap research show <id>                      # a stored result in full;  teammap research list
```

Options: `--json`, `--limit N` (rows per section; 8, or 5 for `relevant`), `--all`, `--max-chars N`, `--repo NAME`, `--fresh`, `--format F` (failures). `--repo` must name a repository in the active roster; an unknown repository lists the available names and exits 2 before indexing. Numeric options (`--limit`, `--max` for `code`, `--max-chars` for research) require an integer value; invalid or missing values also exit 2 with a usage message. A missing index, an unknown query name or an unreadable test output gives a result that says so (exit code 1), not a guess.

FastAPI `api_route` decorators are indexed once per distinct literal HTTP method in `methods` (GET only when omitted); unreadable method expressions are marked `UNKNOWN` and do not match an exact GET query. Older cached indexes refresh automatically. In failure reports, indexed project files are resolved before runtime filtering, so project folders such as `app/internal/` and indexed `internal/*.js` files remain project frames. Node runtime paths such as `node:internal/` and unindexed `internal/errors.js` or `internal/modules/` JavaScript frames remain excluded.

**What a result contains.** The research type and parameters; a short summary; findings by section, each with repo, file, line and symbol where there is one, why it was picked and whether it is **exact** (`=`: from the code's structure, such as a route decorator, a resolved import or a type annotation) or **inferred** (`~`: matched by name, by URL suffix, by a path literal or by words); **gaps** (what the index can't see for this question); the inputs' fingerprint, plus each repo's HEAD and number of uncommitted changes; the stored record's path and id; and which sections were cut. `--limit` and `--max-chars` cut the printed text only: the record keeps every row, and the cut is named with the way to see the rest (`--all`, `research show <id>`). Sizes are in characters; nothing claims to count tokens.

**How each one works.**
- `impact` resolves the query to an endpoint (a path part, with an optional method), a model or a function/class. For an endpoint, consumers are frontend HTTP calls whose resolved URL is the same (exact) or ends the same (inferred). Where a frontend builds URLs at runtime behind a client wrapper (`request('/products/')`), it finds the path literal with the same path shape and HTTP method (inferred) and then the code that calls that API-client property (`api.products.update()`, inferred). Tests are those that import the code (exact), mention its name or URL (inferred), or import a service whose function the handler calls (inferred).
- `failures` reads a saved test output (a file or `-` for stdin) and lists each failed test with its error type, message and stack frames. Frames inside the indexed repos are mapped to the function around them; other project paths are shown as printed. Failures with the same error type, the same message (numbers and quoted values ignored) and the same innermost project frame are grouped. Each failure keeps its line range in the full log, which is copied to `<team>/graph/research/logs/`. The root cause is always reported as not determined: frames show where an error surfaced, not why. The output is only read; nothing in it is run.
- `relevant` ranks the index, the briefs' sections and the episodes by the words they share with the query (camelCase and snake_case split, prefixes of five or more letters, rarer words weigh more) and says which words matched where. It has no embeddings and no model behind it, so it doesn't know synonyms or translate: describe the task in the code's language.

**Validity and storage.** Every call refreshes the index for changed files (by mtime, so uncommitted edits count) and computes a fingerprint over the indexed files' mtimes, the briefs and episodes (impact, relevant) or the log's SHA-256 and the files its frames point into (failures), and the research and index code itself. A stored result is reused only when that fingerprint and the parameters match; otherwise it is recomputed and replaced. `research show` prints a stored result without re-checking it, and says so. Records live in `<team>/graph/research/` in the workspace; the tools never write to the repositories or to the package.

**Limits.** Python and TypeScript only (other repos are listed as not covered, with `teammap arch impact` for service-level callers). Callers are matched by name, so same-named functions elsewhere show up and calls through dependency injection, `getattr` or callbacks may not. URLs assembled at runtime are found only through path literals. Test discovery is by imports, names and URLs, not by running tests or coverage. The parsers know the formats above; another reporter's output is reported as unrecognized.

**Measuring it.** `eval/research_eval.py` compares the current way (the existing teammap queries, then grep and reads) with the research commands, on the same tasks and the same repository state:

```sh
python eval/research_eval.py ~/work/shop/.claude/team/eval/tasks.json --workspace ~/work/shop      # size mode
python eval/research_eval.py ~/work/shop/.claude/team/eval/tasks.json --workspace ~/work/shop --mode agent --confirm-cost --runs 3
```

A task file belongs to one workspace (it names its files), so keep it in `<workspace>/.claude/team/eval/`. It has `repos` (checked for an unchanged state in agent mode) and `tasks`, each with an `id`, a `question` (agent mode), `expect` (strings the answer should contain) and `baseline` and `treatment` steps: `{"cmd": "teammap impact /x GET"}` (run in the workspace, or in a repo with `"cwd"`; no shell) or `{"read": "repo/path", "lines": [a, b]}` (stands for a Read call). Put only read-only commands in it: they run as written. `python eval/research_eval.py --help` has the details.

Size mode runs each task's scripted steps (commands and reads) for both variants and records steps, reads, output characters, seconds and whether the expected facts appear. It compares output sizes, not tokens, and a scripted baseline is not an agent. Agent mode runs `claude -p` on each task's question, told once not to use the research commands and once to use them, and records what Claude Code reports: input, output, cache-read and cache-write tokens, tool calls by name, reads, turns, duration, cost and whether the answer has the expected facts. It checks that the repositories' HEAD, status and diff are the same before and after every run, and stops if a run changed them. Both modes time a cold and a warm `teammap index` and report the size of the index and of the stored results. Results from 2026-10-17 are in [docs/RESEARCH-TOOLS.md](RESEARCH-TOOLS.md).

## Settings (`/settings`)

Everything you'd otherwise edit by hand, in one page (**Settings** in the top bar):

- **Agents & models**: each agent's model (Default, Inherit, Opus, Sonnet, Haiku, Fable, or any model id), name, role, colour and duty; "Set every engineer to …" changes many at once. Saving writes `roster.json` (`"model"` per member) and the agent files: the model goes into each file's `model:` frontmatter line, and the PM's file gets a **Pinned models** section so it stops passing its own `model` for those agents. `init_team.py` keeps the models when it re-renders. Running sessions keep their model until they restart.
- **Team**: team name and the PM command shown in the office.
- **Office layout**: close any side-panel tab (or the whole panel), rooms (Claude sessions, Quality, Infrastructure, Contractors), the Brain and Architecture links, the token pills, assignment lines, the "needs you" banner and the PM hint; pick the first tab and the floor view. Each side-panel tab also has an **×** in the office; closed tabs come back from Settings.
- **Time windows**: the office window and the Brain/task history, applied without a restart. `--hours` and `--brain-days` still override them for that run.

Names, roles, duties, the team name and the PM command are saved exactly as typed, minus the whitespace around them, or refused with a message; nothing else is changed silently. Refused are empty or too long texts, tabs, line breaks and other control characters (the browser itself removes a line break pasted into a one-line box, or turns it into a space), and characters that would break the agent files: `"` `\` `` ` `` `<` `>` `|` `*` in the team name, names and roles, `·` in names, `|` and `<` in duties.

Layout and windows are stored in `<team>/settings.json`. The page only accepts writes from the office itself (same host, JSON requests).

## Renaming agents

Use **Settings**, or edit the `name` fields in `<workspace>/.claude/team/roster.json`, or in `src/aiset/roster.json` when using the bundled sample from a source checkout. The running office picks the change up within a couple of seconds while its page is visible and copies the names into `~/.claude/agents/*.md`, so the agents use their new names too. (You can also run `python src/aiset/sync_names.py` by hand.) Agent sessions that are already running keep the old names until they're restarted.
