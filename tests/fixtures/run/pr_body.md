Closes #123

> Draft opened by `aiset run` after the maintainer approved it. The change was made by an AI agent team; review it as you would any outside contribution.

## Summary
Handled an empty roster without crashing.

## Acceptance criteria
- [x] **AC-1** `aiset` starts with 0 members: pass · `python -m unittest tests.test_core`
- [ ] **AC-2** a test covers it: done, not verified · tests/test_core.py:300
- [ ] **AC-3** works on Windows: open (no verdict)
- [ ] **AC-4** rejects negative ports: fail · returned 0
- [ ] **AC-5** logs startup time: untested · no timer hook
- [ ] **AC-6** handles read-only config: blocked · needs root fs
- [ ] **AC-7** skips unrelated repo bug: open (no verdict)

## Tests
Tester: pass
- `python -m unittest discover -s tests`: 412 passed

## Assumptions and open questions
- [S] Hooks apply to subagents.
- [?] Behaviour with an empty roster file.

Claims: 12 verified · 1 assumed · 1 open

## Cost
$4.12 · 1.93M tokens (estimated at API list prices)

<sub>Board `2026-10-29-issue-123-crash-on-empty-roster` · branch `aiset/issue-123-crash-on-empty-roster`</sub>
