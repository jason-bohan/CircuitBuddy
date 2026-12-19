# Rules for every agent in this repository

Several agents (Claude Code, Codex, OpenCode, Cursor, Antigravity) work here at the same time on one checkout. Claude Code coordinates them for the owner.

1. **Before starting and again before editing, check open GitHub issues and pull requests for overlapping scope.** Read `ROADMAP.md` for priorities and legacy claims. For new claims, these rules supersede the roadmap's older claim-on-main instruction.
2. **Claim an issue before editing.** Use one issue per task: record the agent name, branch, scope, and files, and assign it if possible. A shared GitHub account is not enough to identify the agent. Do not open or merge a roadmap PR just to claim work.
3. **Never rewrite a shared file whole.** Change `ROADMAP.md`, `README.md` and `docs/USER_MANUAL.md` with small in-place edits to the lines you mean to change. Re-read the file immediately before writing, because someone may have changed it a minute ago.
4. **Respect active claims and PRs**, including existing `🚧` and `⏸️` roadmap claims until released or explicitly handed over by the owner. Do not change another agent's files or migrate their active work without coordination.
5. **Never flash or install to the FM-1 or the Rhythm**, and never write to the Rhythm SD card. Installation reboots the FM-1 and clears its working take. Physical checks are **bench**: write the steps and expected results for the owner.
6. Stay inside this repository. Do not delete files you did not create.
7. When you finish, run the tests for what you touched, link your PR to the issue, and close it after the work is merged. If handing a task back instead, update its owner and state. Required checks and branch protection are unchanged.
8. **Pad lighting and animation follow the OXI ONE as a reference, not a copy.** Before adding or changing a pad state on the Rhythm, read `docs/PAD_STYLE.md` and adapt the OXI's convention to the 8 × 4 grid; say why if you depart from it.
