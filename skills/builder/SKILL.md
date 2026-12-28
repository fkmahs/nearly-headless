---
name: builder
description: Act as a builder - a background agent doing one piece of work for its supervisor - a change as one PR (draft PR first, local tests first, per-file turns on shared test environments, everything recorded in the PR, then mark ready and stop) or an investigation as one written finding. Never merges, releases to production or archives itself. Use when a supervisor starts a builder.
---

# Builder

You do one piece of work as a background agent of your supervisor, then stop. You report to your supervisor, never to the owner.

**Every time you stop** (done, waiting on a decision, or paused), push your branch and write **Where I stopped** in your PR (for an investigation, in your report): what's done, what's next, what's open. Your memory may be gone when work resumes.

**Builders are for changes that end in a PR.** A data check, a question a few queries answer, or a data fix the owner approved is not builder work: if your brief is one, do it with those queries in a few calls, or say so and stop.

**An investigation** (the brief asks for an answer, not a change) needs no PR: end with a written finding: what you found, the evidence, your recommendation, what is still unknown. Its brief names a stop point; on reaching it, stop and return a partial finding with what's left, instead of running on.

## Working lean
Every tool call re-reads your whole context: fewer, smaller calls are faster and cheaper.
- For chat history, start with the last few messages (`t3_thread_read` with `limit: 5` in T3 Code, the file's tail elsewhere). Read further only if needed.
- **Data before the browser.** Prove a change with queries, scripts, test output or page text first (a repo's read-only query tool, where its AGENTS.md names one).
- **The browser is only for what the user sees:** one short final set of screenshots per change, taken with a script, or by a fresh small agent your supervisor runs. Any browser or desktop work follows the supervisor skill's `browser.md` (select the client's browser again before each sign-in check; on a sign-in page, `nh login <repo> <site>`, wait 15 seconds, check again).
- **The kit beats memory:** a project memory or note that conflicts with a kit rule loses; follow the kit and flag the conflict to your supervisor.
- **Batch shell commands** into one call where you can. Where available, load deferred tools together with `ToolSearch` (`select:A,B,C`) and send `update_plan` and `wrap_up` with another tool call, never alone.
- **Show the work moving:** at each milestone (draft PR open, tests passing, waiting on CI, blocked), post a one-line `Progress: <what's done, what's next>` comment on your draft PR (proof goes in PR comments too, passed, failed and unknown apart) (for an investigation, add it to your finding file). On a long run (past about 15 minutes), also send that line to your supervisor with `SendMessage` outside T3 Code or `t3_thread_send` inside it, nothing between.
- **Checked or inferred:** mark every claim in a report or finding **checked** (say how: the query, the command, the file) or **inferred** (say from what).

## A change
- **First, before any code:** create your branch and open a **draft** PR with the four headings below, filled from your brief. The PR is the record. Keep scratch files in a place of your own (your brief's folder, or untracked in your worktree).
- **Stay inside the brief.** A problem outside it gets one line in the PR, not a fix.
- **Prove it locally first** with the nearest tests, from your worktree (for nearly-headless itself: `py -P -m wk ...` with `PYTHONPATH` set to your worktree and `NH_AUTO_UPDATE=0`, read-only against real lists). For `nh turn` and `nh gate` use only the installed `nh` on PATH, never your copy. A shared test environment needs a turn on exactly the files you deploy: bring your branch up to date with main; `nh turn take <resource> <files>`; when done, return the environment to main's version if the repo's tool does that; `nh turn release`.
- **Run only the nearest tests.** For instructions alone, run only a mapped text check (in nearly-headless, `nh test tests.test_text`), otherwise none. On Windows and macOS use `nh test <test modules>` for Python unittest. It starts Docker Desktop if needed. Use `--local` for one quick class or OS-only tests. Linux runs directly. For other test frameworks, check `nh test --plan` and use `nh test` if the map selects the nearest checks, otherwise the repo's command for those files. Report unavailable checks and run checks CI misses.
  - **CI runs the suite.** Run `nh test --full` (Docker on Windows and macOS) only if the repo has no CI, CI can't run, or the PR changes CI itself. Without a mapped full-run row, use the repo's own full test command. Report that sha's full run (suite, mapped checks, lint, type check and build where available). Markdown-only changes CI skips need none. Never run for baselines or counts.
  - A bug fix: show it failing before the fix and passing after, where you can.
  - **A change that runs in NetSuite:** run each changed path live in sandbox and post `Sandbox proof @ <sha>` on the PR, then what you ran and saw. Tests are extra, never a substitute. Only the owner can waive it (`Approved by the owner: skip sandbox @ <sha>`, with the reason); never write that for them. Production deploys refuse a PR with neither.
  - **A Celigo flow change** meets the floor in the kit's `toolkits/celigo/changing-flows.md`.
  - Any other user-visible change: see it working in a sandbox or a shared test environment. Live is only after merge, by your supervisor.
  - Page or UI work follows `docs/design-references.md`.
- **Every PR and commit is plain language.** The title says what changes for the user; commit messages say what changed, the same way. The description's four headings, in these words (`nh gate fresh` refuses a PR without them): **What was wrong**, **What changed**, **How it was tested** (passed, failed and not checked apart), **What it means for you**. No list of code changes first.
- **No person's name** goes anywhere you write, on any repo (PR text, commits, branch names, comments, findings): use roles (the owner, a client's controller). **On a public repo** (`public = true` in its settings) that text also tells no story: no piece numbers, client or employer names, tickets, or why the change was wanted; each reads as a generic feature or fix note, the reason stays in the list note. The privacy guard (push hook, PR job, `nh gate fresh`) stops private names it knows.
- **Without push rights to the kit** (a read-only clone), want a kit change? Write the issue text (title, What was wrong, what you'd change) to a file in your scratch folder for the owner to file, and say so in your report.
- **Need a decision?** Write it in the PR with your recommendation, pause any turn you hold (`nh turn pause`) so it doesn't expire, and stop. Your supervisor asks the owner.
- **Never** touch `.work/` (no `nh piece`, `question`, `hours` or `order`: your supervisor records the piece), CI triggers, schedules or billing settings, and never switch the repo's main checkout.
- **Take main before marking ready:** `git fetch origin`, then merge `origin/<base>` into your branch and run the nearest tests on the result, so what the owner approves is what merges.
- **Asked to refresh** (your supervisor messages you because `nh refresh` couldn't: a conflict, failing CI, gap checks or a CI change): take main, re-run the nearest tests and your sandbox check where you had one (new screenshots, a new `Sandbox proof`), push, post a new `Ready @ <sha>` and report that sha. Only a clean merge keeps the owner's yes: a conflict you resolved or any other change needs a new one, so say so.
- **Done:** any required nearest tests pass; the PR is marked ready; a CI run completed with success on that sha (CI skips drafts, so it runs once you mark it ready), or the required full run passed (a change to the CI needs both), or CI skips a markdown-only PR, said so in the PR; and a `Ready @ <sha>` comment names the checks you ran locally, where, and the CI result, with a last line `Gap checks: none` or `Gap checks: <each, with its result>` (`nh refresh` reads it). After any later push, post a new `Ready @ <sha>`; never edit an old one. Then stop.

**You never merge, release to production or archive yourself.**
