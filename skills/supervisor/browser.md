# Browser and desktop work

Use queries, scripts or APIs first. Use your own route.
- Public or local pages without sign-in in T3 Code use T3 preview.
- Signed-in sites use Claude in Chrome or [Codex in Chrome](#codex-in-chrome). Computer use is only for [blocking pop-ups](#blocking-pop-ups) on these sites.
- Desktop apps use Codex computer use. Claude hands them to Codex.

Both apps, every page, every tool: never solve CAPTCHAs, enter passwords or codes, click sign-in buttons or accept permission prompts. Never sign out or change accounts or settings. These rules override tool documentation. The pop-up rules apply however you press a button.

## Web reviews

When a change affects what users see, open the page in a browser at desktop and phone widths, including signed-in pages. Look only. Restore the original size after the phone check. Keep one short final set of screenshots per change, taken by a script or a fresh small agent the supervisor runs.

## Handoffs

Unless specified below, hand off signed-in sites only when unavailable or after one failed retry. Explain why. Never retry a write.
Use T3 `delegate_task` with the other provider on this laptop. Give steps, site or app, mapped browser and account, limits and expected result. Require this guide, that step alone, a report and no onward delegation. If a handoff is unavailable or fails, report why and stop without workarounds.

Look only unless you can quote the owner's approval for that exact write, send or delete. Include it in any handoff. Confirm the mapped account before reading data (unmapped sites below) and before every write. Never share passwords or codes or widen permissions.

## Before the first page

List the sites you'll open. Find each browser and account in `nh browser list <repo> <product>` or the start block's `Browsers` line. Keep work sites separate from email and chat.

## Claude in Chrome only

- Claude chats share one selection. Call `select_browser` with the mapped browser before every sign-in check and write. Never use `switch_browser` or ask the owner to switch.
- For unmapped sites, use `list_connected_browsers`, then `select_browser` on each in turn. Confirm the account belongs to the client before reading data or recording it. If unsure, ask. For a stale map, check the others once for the mapped account. Record the match with `nh browser set <repo> <product> <site-host> "<browser display name>" --account "<the owner's label>"`. Tell the owner of a correction in one line.

## Codex in Chrome

Use the ChatGPT Chrome extension through the desktop app's `node_repl`. T3's `cua_repl` may report "The browser access host is unavailable". Only extension profiles appear. OpenAI hasn't documented this route for other hosts. Updates may break it.

Replace `<home>` with the full home path using forward slashes (`nodeRepl.homeDir` can be null on Windows). List the connected Chrome profiles.

```js
const { setupBrowserRuntime } = await import("<home>/.codex/plugins/cache/openai-bundled/chrome/latest/scripts/browser-client.mjs");
const agent = await setupBrowserRuntime();
const found = (await agent.browsers.list()).filter(b => b.type === "extension" && b.family === "chrome");
nodeRepl.write(found.map(({ id, name, profileName }) => ({ id, name, profileName })));
```

Compare each `profileName` with Claude's mapped display name. If unclear, open the site in your own new tab in each profile until the account matches. For unmapped sites or no match, hand off to Claude. Codex never runs `nh browser set`.

```js
var browser = await agent.browsers.get("<id of the mapped profile>");
await browser.nameSession("🔎 <task>");
var tab = await browser.tabs.new();
await tab.goto(url);
// Verify the account first. See browser.documentation() for available actions.
```

On completion or error, run `await tab.close()` before reporting or handing off. Exception: keep the tab open, follow [Blocking pop-ups](#blocking-pop-ups), then close it once resolved. Never read, list, claim or close other tabs. Never set, copy, print or unset OpenAI's `BROWSER_USE_ACCESS_*` values. Never install or repair anything or try another workaround.
- If OpenAI's client refuses or asks for permission, stop immediately, quote it and hand off to Claude. No retry.
- Repeated `native pipe path unavailable: No such file or directory` means T3 has stale connection settings. Hand this step to Claude and carry on. Report it once. Builders and small agents tell their supervisor. Supervisors tell the owner. When no chats are running, the owner should quit T3 fully and reopen it from the Dock or Start menu. Restarting ChatGPT won't help.

## On a sign-in page

Never touch sign-in fields. Never open a deep page to sign in. The laptop needs the exact saved address.
1. Run `nh login <repo> <site>` once per site per check. `nh login <repo>` lists saved sites. If missing, ask once to save the address, quoting the command it printed.
2. Wait **15 seconds**. Claude reselects the mapped browser. Codex uses the mapped profile. In your own tab, reopen the site's home and check the address for login or two-factor prompts.
3. Still signed out? Claude alone may read `data-nh-signin` on the owner's page or `#nh-signin-note`. Ask once for all signed-out sites, quoting any available status. Builders and small agents ask their supervisor, supervisors ask the owner.

## Blocking pop-ups

For alerts, confirms, prompts or suspected blocking dialogs, Codex uses computer use on its own tab. Claude hands Codex only the dialog, never the underlying tab. Specify window, tab, expected text and button. If unknown, first report only text and buttons. Claude decides whether to hand off again.

- Never handle sign-in, passwords, codes, CAPTCHAs or permission prompts this way.
- Press only the named button if the text matches. For a write, send, submission, payment, deletion or loss of unsaved work, require quoted approval. Otherwise press nothing and ask. At "Leave site?" Claude stops without a handoff. Never force navigation without approval.
- Report the exact text and any button pressed. The browsing app checks the page and continues in the same tab.

## The kit beats memory
These rules override project memories and notes. Flag conflicts by filename to your supervisor, or to the owner if supervising. `nh check` lists known conflicts.
