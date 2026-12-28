# Changing Celigo flows: the minimum standard

**This is the floor, never the ceiling.** It sets the least care any change to a Celigo flow gets: mappings, formulas, hooks, scripts, imports, exports. It does not cap how careful you are. When a change is risky, new or touches real money, go further: more records, more cases, a longer watch. Use your judgement above the floor; never go below it.

**This page grants no permission.** Each of these needs the owner's yes, naming every flow it affects, the record and the rollback: creating or running a copy in a live account, any live PUT, switch-on, and rollback. One yes may cover several of them if it names them. Use a sandbox where there is one. A builder stops and asks through its supervisor.

## Why it exists

Celigo runs mappings on more than one engine, and they differ: a formula that works in the cloud mapper can fail on every record in a NetSuite distributed import, whose mapping runs inside NetSuite. Live editors carry a risk too: a preview or a stray click can save a test change live.

## The floor: 7 rules

1. **Name the engine, prove it there.** For each changed piece, name the engine it runs on: Celigo's cloud mapper; preMap and postMap hooks in Celigo's cloud; the NetSuite-side SuiteScript compile for a NetSuite distributed import's mapping; NetSuite's own scripts. Prove the change on that engine. Proof on another engine counts as **inferred**, not checked.
2. **New on that engine means proof first.** Anything not already running live on that engine (a helper, a path form, a hook API, a field) is proven there before switch-on. If it can't be, the owner's yes to switch-on must also say that switch-on is the test.
3. **Prefer a switched-off copy** to editing a live resource. Limit the copy's export to one chosen record.
   - **Its own parts:** the copy has its own imports, exports and scripts. Before editing, check that no live flow uses their IDs: changing a shared resource changes every flow that uses it. If one is shared, give the copy its own new one, or stop and ask: the owner's yes to change a shared resource names every flow that uses it, and the first-run watch (rule 5) covers each.
   - **What its run proves:** a disabled flow runs in [test mode](https://docs.celigo.com/hc/en-us/articles/16837144477339), which handles only the first page of data and, on current versions of Celigo's NetSuite bundle and SuiteApp, saves no NetSuite records (older ones can). It doesn't prove the save: say so, and mark the save **inferred**. A NetSuite-side mapping is **checked** only if it was seen to execute inside NetSuite; otherwise it is **inferred** and rule 2 applies: the yes must say that switch-on is the test.
   - **Before the run:** check hooks for live calls, which can still write in test mode, and confirm the bundle and SuiteApp versions save nothing in it. If a hook makes a live call, stub it or get a yes that names it. If the versions aren't confirmed, the run counts as a live write and needs a yes that says so.
   - **If a live change is needed:** only by API PUT, with a saved backup file of the resource first, a read-back diff after, and the rollback ready.
4. **Never open a live Celigo editor** (mapping, script or preview). Editors and previews only on resources that are switched off.
5. **Watch the first run after switch-on**, the whole run, not just the first few records. For any error the change caused, or that can't be ruled out, do the rollback the owner's yes covered, then report at once. Report errors that were there before; don't roll back for them.
6. **Reviews check the proof against this floor**, not against the last change's runbook.
7. **Leave test notes in the repo** with every change: what ran where (which engine, which flow or copy, which record), and what was **checked** versus **inferred**.

## Words used here

- **Switched off:** the flow is disabled, and every resource being edited is used by no enabled flow.
- **Switch-on:** the moment the change reaches live, by enabling the copy or by the PUT to a live resource.
- **Rollback ready:** the backup file is saved and the exact command that puts it back is written down before the change goes live.
