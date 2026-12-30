# Merge, release, tear down

## Before the yes: review by what the change does, two rounds at most
Review by what a change does, not its file type. Anything that changes what agents or code do (skills, hooks, code, tests, settings, workflows) is reviewed, each round by a fresh read-only subagent (not a fork; it posts nothing):
1. In T3 Code use `delegate_task` for round 1, **Opus** reviewing Codex builds and **Codex** reviewing Claude builds. Outside T3 Code or without Codex, use fresh **Opus** and disclose the fallback on the PR. Give PR link, sha, repo and, for visible page changes, URL, environment and mapped account. Review the full PR per `brief.md`. Report blockers (broken behaviour, data loss or exposure, bypassed approval, missed goal) and up to three should-fixes. Skip nits. Send blockers and cheap fixes to the builder.
2. Round 2 uses **Sonnet**. Give only the first findings and `git diff <round-1 sha> <new sha>` to verify fixes. If nothing needed fixing, review the full PR.
3. Never more than two rounds: after round 2, check any last fix yourself; anything left is a risk in the approval request.

Skip review only for wording or typos with no behaviour change. Post on the PR (`Review skipped: wording only, no behaviour change`). A skill's wording is behaviour: it changes what agents do. Shas that only merge main or bump the version need no new review. Name each reviewer's model on the PR with its findings and their handling.

A reviewer of a NetSuite PR bound for production is also briefed with the kit's `toolkits/netsuite/audit.md`. Celigo flow changes: reviewers check proof against, and whoever switches on follows, `toolkits/celigo/changing-flows.md`.

For "Needs the latest main", run `nh refresh --pr <N>` in the PR repo. A clean merge with green CI gets a new `Ready @ <sha>`. On refusal, ask the builder to refresh, rerun mapped checks, retake screenshots and report the sha. Refresh each release after the previous merge.

Before asking for the owner's yes and after every refresh, run `CONTRIBUTING.md` pre-merge checks at the exact PR commit and record results in the Ready comment.

## What a yes covers
- A yes covers only the PRs and the scope it names, at the sha you brought it.
- A yes given before a PR exists covers building it. The merge still needs the exact sha brought back, unless the owner's words say to merge as soon as review is clean; then post that carried-over yes on the PR, quoting the owner's words, before `nh merge`.
- "Deploy" or "release" names production separately: a merge yes is never a production yes, and "release when confident" covers only what it names.

## Merging, on the owner's yes given to you
From the PR's repo, run `nh merge --pr <N> --sha <approved sha>` (add `--piece P<n>` to set the piece merged, `--release vX.Y.Z` where the repo releases by tag; `--dry-run` prints the steps). Never merge another way (a hook refuses `gh pr merge` and apps' merge tools). `nh merge` posts the approval, runs `nh gate fresh`, requires green CI on that head (or none, for a markdown-only PR its CI skips; it says so), merges (never squash or rebase), confirms the merge holds exactly the approved files, then sets the piece, tags and releases where asked, and tears down. It stops at the first failure with a plain reason; fix what it names and run the same command again: it resumes after the merge. If the gate refuses because main moved, refresh as above and run it again; ask the owner again only when it says a new yes is needed. A `LEFT` line (a branch still checked out locally) gives the commands to finish, and the run still succeeds.

Run `nh test --full` (Docker on Windows and macOS) only if the repo has no CI, CI can't run, or the PR changes CI itself. Without a mapped full-run row, use the repo's own full test command. CI changes include workflows and test selection. The full run must pass on the exact version the owner approves and their yes must name it. Never switch the repo's main checkout.

A stacked PR GitHub calls CONFLICTING while git merges it cleanly: merge main into the PR, check its code is identical to the approved sha (`git diff --quiet <sha> <new head> -- . ":!.work"`), post that on the PR, and once CI is green on the new head, `nh merge` it without a new yes.

## Releasing
Production gets only what is merged, from main, with its own yes; `nh merge` never deploys. Before asking for a production yes on a NetSuite change, check the PR has `Sandbox proof @ <sha>` (what was run and seen) at its head, or the owner's `Approved by the owner: skip sandbox @ <sha>` with a reason; a refresh needs a new proof. Never write the skip for the owner. The deploy tool refuses without one. A repo that releases by tag (this kit) releases with `nh merge ... --release vX.Y.Z` (it checks the version, tags the merge commit and runs the repo's release steps); any other repo needs `release = [...]` in its settings first (`[]` tags only), since a pushed tag can trigger a deploy.

## Tearing down a piece that ends without a merge
**A piece that ends `done` with a builder** (its outcome is in the note): `git fetch origin`, then check each of the builder's branches, whatever its name (including `worktree-agent-<id>`), has no commits outside the base branch (`git rev-list --count origin/<base>..<branch>` prints 0). If any has, keep its PR and branches and ask the owner before deleting them, as a numbered Needs you item. If none has, close its PR if any, then `git worktree remove <worktree>`, `git branch -d <branch>` (and the worktree's own base branch, also `-d`), and `git push origin --delete <branch>` where a remote copy exists; confirm `git ls-remote --heads origin <branch>` prints nothing.
