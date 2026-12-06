# Changing Celigo flows: the minimum standard

**This is the floor, never the ceiling.** It sets the least care any change to a Celigo flow gets: mappings, formulas, hooks, scripts, imports, exports. It does not cap how careful you are. When a change is risky, new or touches real money, go further: more records, more cases, a longer watch. Use your judgement above the floor; never go below it.

## Why it exists

A mapping formula was proven only in Celigo's cloud mapper, then switched on in a NetSuite distributed import, whose mapping runs inside NetSuite as Celigo's SuiteScript. The two engines differ: every record failed until the change was rolled back 8 minutes later. Good practice (a switched-off copy flow, run live on one chosen record) had lived only in notes, never in a written process. Editor rules were loose too: closing a preview once saved a test formula live, and an agent once clicked Save in a live script editor.

## The floor: 7 rules

1. **Name the engine, prove it there.** For each changed piece, name the engine it runs on: Celigo's cloud mapper; preMap and postMap hooks in Celigo's cloud; the NetSuite-side SuiteScript compile for a NetSuite distributed import's mapping; NetSuite's own scripts. Prove the change on that engine. Proof on another engine counts as **inferred**, not checked.
2. **New on that engine means proof first.** Anything not already running live on that engine (a helper, a path form, a hook API, a field) is proven there before switch-on. The only exception is the owner's explicit yes to let switch-on be the test, with the rollback ready.
3. **Prefer a switched-off copy.** Prove on a switched-off copy of the flow, run on one chosen record, rather than edit a live resource. A live change is made only by API PUT, with a saved backup file of the resource first, a read-back diff after, and the rollback ready.
4. **Never open a live Celigo editor** (mapping, script or preview). Editor previews only on resources that are switched off.
5. **Watch the first run after switch-on**, the whole run, not just the first few records. Any error: roll back first, report after.
6. **Reviews check the proof against this floor**, not against the last change's runbook.
7. **Leave test notes in the repo** with every change: what ran where (which engine, which flow or copy, which record), and what was **checked** versus **inferred**.

## Words used here

- **Switched off:** the flow or resource is disabled in Celigo, so no schedule or event runs it.
- **Rollback ready:** the backup file is saved and the exact command that puts it back is written down before the change goes live.
