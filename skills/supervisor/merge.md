# Merge, release, tear down

## Before the yes: review by what the change does, two rounds at most
Review by what a change does, not its file type. Anything that changes what agents or code do (skills, hooks, code, tests, settings, workflows) is reviewed, each round by a fresh read-only subagent (not a fork; it posts nothing):
1. Round 1: a fresh **Opus** reviewer (`model: "opus"`), given only the PR link, sha and repo, reviews the full PR (reading it; tests as `brief.md` says) and reports blockers (breaks behaviour, loses or exposes data, skips the owner's yes, contradicts the PR's goal) and at most 3 should-fix; no nits. Message the builder the blockers and cheap should-fixes.
2. Round 2: a fresh **Sonnet** reviewer (`model: "sonnet"`), given only the fix diff (`git diff <round-1 sha> <new sha>`) and the round-1 findings, checks it resolves them. With nothing to fix after round 1, round 2 reviews the full PR. Never resume the round-1 reviewer.
3. Never more than two rounds: after round 2, check any last fix yourself; anything left is a risk in the approval request.

Only a pure typo or wording fix that changes no behaviour skips review, and the skip is posted on the PR in one line (`Review skipped: wording only, no behaviour change`). A skill's wording is behaviour: it changes what agents do. Shas that only merge main or bump the version need no new review. Name each reviewer's model on the PR with its findings and their handling.

A reviewer of a NetSuite PR bound for production is also briefed with the kit's `toolkits/netsuite/audit.md`. Celigo flow changes: reviewers check proof against, and whoever switches on follows, `toolkits/celigo/changing-flows.md`.

Before asking, clear the PR's `nh check` finding "Needs the latest main" with `nh refresh --pr <N>`, from the PR's repo: a clean merge of main with green CI gets a new `Ready @ <sha>`. When it refuses (it says why, changing nothing), message the builder to refresh (take main, re-run the mapped checks, re-screenshot, report the new sha). A batch of releases goes in order, each refreshed after the one before merges.

## What a yes covers
- A yes covers only the PRs and the scope it names, at the sha you brought it.
- A yes given before a PR exists covers building it. The merge still needs the exact sha brought back, unless the owner's words say to merge as soon as review is clean; then post that carried-over yes on the PR, quoting the owner's words, before `nh merge`.
- "Deploy" or "release" names production separately: a merge yes is never a production yes, and "release when confident" covers only what it names.

## Merging, on the owner's yes given to you
From the PR's repo, run `nh merge --pr <N> --sha <approved sha>` (add `--piece P<n>` to set the piece merged, `--release vX.Y.Z` where the repo releases by tag; `--dry-run` prints the steps). Never merge another way: the merge-guard hook refuses `gh pr merge` and an app's own merge tool, but can't see `gh api` or the web page. `nh merge` posts the approval, runs `nh gate fresh`, requires green CI on that head (or none, for a markdown-only PR its CI skips; it says so), merges (never squash or rebase), confirms the merge holds exactly the approved files, then sets the piece, tags and releases where asked, and tears down. It stops at the first failure with a plain reason; fix what it names and run the same command again: it resumes after the merge. If the gate refuses because main moved, refresh as above and run it again; ask the owner again only when it says a new yes is needed. A `LEFT` line (a branch still checked out locally) gives the commands to finish, and the run still succeeds.

Where green CI isn't the proof (no CI, CI that can't run, or a PR that changes the CI itself: `.github/workflows/`, or anything the CI runs to decide what it tests), the **full run** must pass on that exact version, in the builder's worktree or a fresh one at that commit, and the owner's yes must name it. Never switch the repo's main checkout: other supervisors record their work there.

A stacked PR GitHub calls CONFLICTING while git merges it cleanly: merge main into the PR, check its code is identical to the approved sha (`git diff --quiet <sha> <new head> -- . ":!.work"`), post that on the PR, and once CI is green on the new head, `nh merge` it without a new yes.

## Releasing
Production gets only what is merged, from main, with its own yes; `nh merge` never deploys. Before asking for a production yes on a NetSuite change, check the PR has `Sandbox proof @ <sha>` (what was run and seen) at its head, or the owner's `Approved by the owner: skip sandbox @ <sha>` with a reason; a refresh needs a new proof. Never write the skip for the owner. The deploy tool refuses without one. A repo that releases by tag (this kit) releases with `nh merge ... --release vX.Y.Z` (it checks the version, tags the merge commit and runs the repo's release steps); any other repo needs `release = [...]` in its settings first (`[]` tags only), since a pushed tag can trigger a deploy.

## Tearing down a piece that ends without a merge
**A piece that ends `done` with a builder** (its outcome is in the note): `git fetch origin`, then check each of the builder's branches, whatever its name (including `worktree-agent-<id>`), has no commits outside the base branch (`git rev-list --count origin/<base>..<branch>` prints 0). If any has, keep its PR and branches and ask the owner before deleting them, as a numbered Needs you item. If none has, close its PR if any, then `git worktree remove <worktree>`, `git branch -d <branch>` (and the worktree's own base branch, also `-d`), and `git push origin --delete <branch>` where a remote copy exists; confirm `git ls-remote --heads origin <branch>` prints nothing.
