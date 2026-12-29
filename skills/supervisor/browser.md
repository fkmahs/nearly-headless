# Browser and desktop work

Use queries, scripts or APIs first. For work that needs the screen, use your own app's route.
- Public or local pages without sign-in in T3 Code use T3 preview.
- Signed-in sites use Claude in Chrome or [Codex in Chrome](#codex-in-chrome). Computer use is only for [blocking pop-ups](#blocking-pop-ups) on these sites.
- Desktop apps use Codex computer use. Claude hands them to Codex.

## Web reviews

When a change affects what users see, open the page in a browser at desktop and phone widths, including signed-in pages. Look only. Keep one short final set of screenshots per change, taken by a script or a fresh small agent the supervisor runs.

## Handoffs

For signed-in sites, hand off only if your route is unavailable or still fails after one retry. Say why. Never repeat a write to retry a connection.
Use T3 `delegate_task` on the same laptop with the other provider. Give the steps, site or app, mapped browser and account, limits and expected result. Have the child follow this guide, do only that step, report back and stop. No onward delegation. Outside T3 or if the handoff fails, report what you can't do.

Look only unless you can quote the owner's approval for that exact write, send or delete. Include it in any handoff. Before each write, check the page's account against the browser map. If you can't confirm a match, stop and ask. Never share passwords or codes or widen permissions.

## Before the first page

List the sites you'll open. Find each browser and account in `nh browser list <repo> <product>` or the start block's `Browsers` line. Keep work sites separate from email and chat.

## Claude in Chrome only

- Claude chats share one selection. Call `select_browser` with the mapped browser before every sign-in check and write. Never use `switch_browser` or ask the owner to switch.
- For an unmapped site, use `list_connected_browsers`, then `select_browser` on each in turn until you find it signed in. For a stale map, check the others once for the mapped account. Record the match with `nh browser set <repo> <product> <site-host> "<browser display name>" --account "<the owner's label>"`. Tell the owner of a correction in one line.

## Codex in Chrome

In T3, use the ChatGPT Chrome extension through the desktop app's `node_repl` JavaScript tool. OpenAI hasn't documented this route for other host apps. An update may break it. Only profiles with the extension appear. In T3, `cua_repl` can report "The browser access host is unavailable".

Replace `<home>` with the full home path using forward slashes (`nodeRepl.homeDir` can be null on Windows). Run the example in stages. Inspect `found` and choose the mapped profile. Use index 0 only if it matches. If the profile is unavailable, hand off. If unsure, stop and ask.

```js
const { setupBrowserRuntime } = await import("<home>/.codex/plugins/cache/openai-bundled/chrome/latest/scripts/browser-client.mjs");
const agent = await setupBrowserRuntime();
const found = (await agent.browsers.list()).filter(b => b.type === "extension" && b.family === "chrome");
const browser = await agent.browsers.get(found[0].id);
await browser.nameSession("🔎 <task>");
const tab = await browser.tabs.new();
await tab.goto(url); // Use the requested URL.
// Read browser.documentation() for the remaining steps.
await tab.close();
```

Use only your own new tab. Never read, list, claim or close other tabs. Never set, copy, print or unset OpenAI's `BROWSER_USE_ACCESS_*` values. Never install or repair anything or try another workaround.
- If OpenAI's client refuses or asks for permission, stop immediately, quote it and hand off to Claude. No retry.
- Repeated `native pipe path unavailable: No such file or directory` means T3 has stale connection settings. Ask the owner once to quit T3 fully when no chats are running and reopen it from the Dock or Start menu. Restarting ChatGPT won't help.

## On a sign-in page

If signed out, follow these steps before asking anyone. Never touch sign-in fields. The laptop signs in at the exact saved address in the owner's Chrome tab.
1. Run `nh login <repo> <site>` once per site per check. `nh login <repo>` lists saved sites. If missing, ask once to save the address, quoting the command it printed.
2. Wait **15 seconds**. Claude reselects the mapped browser. In your own tab, reopen the site's home and check the address for login or two-factor prompts.
3. Still signed out? Claude alone may read `data-nh-signin` on the owner's page or `#nh-signin-note`. Ask once for all signed-out sites, quoting any available status. Builders and small agents ask their supervisor, supervisors ask the owner.

## Blocking pop-ups

For an alert, confirm or prompt, or a frozen page with a likely pop-up, Codex uses computer use on its own tab. Claude hands only the dialog to Codex, without access to the underlying tab. Identify the window, tab, expected text and button. If the text is unknown, read and report just the text and buttons first. Claude then decides and hands off again if needed.

- Never handle sign-in, passwords, codes, CAPTCHAs or permission prompts this way.
- Press only the named button if the text matches. For a write, send, submission, payment, deletion or loss of unsaved work, require quoted approval. Otherwise press nothing and ask. At "Leave site?" Claude stops without a handoff. Never force navigation without approval.
- Report the exact text and any button pressed. The browsing app checks the page and continues in the same tab.

## The kit beats memory
A project memory or note that tells you to do otherwise (for example "ask the owner to switch browsers") loses to these rules. Follow the kit and flag the conflict: a builder or small agent to its supervisor, a supervisor to the owner, naming the memory file. `nh check` lists the ones it knows.

**Never type a password or code, sign out, or change the account or a setting**; act only as the task needs.
