# Starting a builder

Give background builders the `builder` skill and brief below. At launch record the worktree's actual branch with `nh piece set <repo> <product> <id> --branch <branch> --chat <builder>`. Update it on switches.

- In T3 Code check `orchestrator_capabilities`, then use `delegate_task` (async, Codex provider, current default coding model). Include your thread ID in the brief. Record `t3:<taskId>` and save `childThreadId` in the piece's note for fixes via `t3_thread_send`. Completion wakes you. Never poll. Use worktree isolation within your project. For another repo, specify its path and have the builder create its own worktree there from freshly fetched `origin/main`.
- If Codex is unavailable or over quota, use Claude and tell the owner why in one line.
- Outside T3 Code, use Agent with `isolation: "worktree"` and record `agent:<name>`.

The brief, sized to the piece:
- the product's **standing orders, verbatim** (`nh order list`);
- **goal** and why, in the owner's words; for a public repo (`public = true` in the settings), only the generic what and why: no client, employer, people or piece numbers, since the builder's public text follows the brief. The private reason stays in the list note;
- **scope**;
- **acceptance**: what done looks like;
- **how to verify**;
- **forbidden**;
- **what to report**: the PR, its head sha and CI's result on it, and the nearest tests it ran locally with their result (tests as below);
- where available, one `ToolSearch` call for all deferred tools (`select:A,B,C`);
- a **scratch folder of its own**, named after its piece (builders that share one overwrite each other's files);
- for an investigation, a **stop point** sized to the question (e.g. "after 30 tool calls, or once the cause is found"): there it returns a partial finding with what's left.

## Not builder work
Any agent starts at tens of thousands of tokens, and a builder adds a worktree, a PR and tests. Only a code change that ends in a PR gets one. Everything else, cheapest first:
- **Yourself:** a check that takes a handful of steps: a lookup, a question a few read-only queries answer. Where a repo's AGENTS.md names a read-only query tool (a client repo's API query tool, for example), query first; the browser is only for what users see.
- **A fresh small agent**, short query-first brief, no worktree, no sandbox tests, no browser except for an approved write itself or a [web review](browser.md#web-reviews) or handoff under `browser.md`: a reconciliation, a run over many records, a production run, an investigation, more than a few pages of browser work, a data fix the owner already approved. It returns only its conclusion; that goes in the piece's note.
- **A scope change mid-run:** stop the agent and start a fresh one with the new short brief. Never resume it with a re-brief: a resumed agent re-reads its whole old context on every call.
- **Small follow-ups** get fresh agents. Resume builders only for their PR's fixes or a refresh `nh refresh` can't do. Replace unreachable builders from the PR and note.

## Tests in a brief, a review or a message
Leave the suite to CI except as `merge.md` requires. Never ask for baselines or before-and-after counts.
- Ask for the nearest tests only. Instructions alone need only their mapped text check, if any. On Windows and macOS use `nh test <test modules>` for Python unittest (starts Docker Desktop), `--local` for one quick class or OS-only tests. For other repos use `nh test` if the map selects the nearest checks, otherwise the repo's command for those files.
- Include the [web review](browser.md#web-reviews) in briefs and reviews for visible page changes.
- A reviewer runs no automated tests: CI's result on the sha and the builder's `Ready @ <sha>` comment are the proof. Told to check a fix, it may run that fix's nearest tests;
- a refresh or review-fix message says "re-run the nearest tests", never "run all the tests".

## Reading what comes back
- Its claims are marked **checked** (with how) or **inferred** (from what). Relay an inferred claim as inferred, or check it first with one command.
- While it runs, its PR's latest `Progress:` comment is where it stands (`gh pr view <N> --comments`); on a long run it also messages you that line at each milestone.
