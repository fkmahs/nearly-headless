# Browser and desktop work

For every chat doing browser or desktop work. Handoffs need T3 Code; elsewhere, use your own tools under the same rules, or report what you can't do.

Do the step yourself if it is your app's below; otherwise hand it off. Never delegate what queries, scripts or APIs can answer.

- Requested public or local browsing without sign-in: T3 preview in either app.
- Signed-in sites: Claude in Chrome, never computer use except for [blocking pop-ups](#blocking-pop-ups). Codex delegates to Claude.
- Desktop apps: Codex computer use. Claude delegates to Codex.

Use T3 `delegate_task` on the same laptop with the other provider. Give exact steps, site or app, mapped browser and account label, if any, prohibitions and expected result. Tell the child to follow this file, do only that step itself, never delegate it on, then report back and stop. Quote the owner's approval for any write, send or delete; without one, the child only reads. Sign-in follows the steps below. Never widen permissions or include passwords or codes. If unavailable or unsuccessful, report why and stop without workarounds.

## Blocking pop-ups

If Claude in Chrome reports an open alert, confirm or prompt, or the page stops responding and a pop-up is likely, Claude hands only the pop-up to Codex computer use without asking the owner. Name the browser window and tab, the expected text and the button to press. If you don't know the text, ask Codex only to read it and report the text and buttons; then decide and hand off again.

- For any write, including a deletion, send, submission or payment, or loss of unsaved work, quote the owner's approval for that action in the handoff. Without it, press nothing and ask for it.
- Never hand off passwords, codes, sign-in, CAPTCHAs or browser, system or app permission prompts.
- Codex reads the text and presses only the named button, only if the text fits Claude's description and needs no approval the handoff lacks. Otherwise press nothing and let Claude decide. Report the exact text and what you pressed, if anything, then stop.
- Claude checks the page and continues in the same tab.

At “Leave site?” Claude's navigation stops on its own. No handoff. Never force navigation without the owner's approval.

## Claude in Chrome

Claude in Chrome has **one selected browser shared by every chat**: another chat may have switched it since your last step. Work sites belong together in one browser; a browser used for email and chat is kept separate. Your list's browser map (`nh browser list <repo> <product>`; the start block's `Browsers` line) names the browser and account for each site.

## Before the first page
1. **List every site** the work will open.
2. **Find each one's browser:** the map's; for a site the map lacks, check the connected browsers (`list_connected_browsers`, then `select_browser` each in turn, open the site, keep the first one already signed in). Record it: `nh browser set <repo> <product> <site-host> "<browser display name>" --account "<the owner's label>"`. Never `switch_browser`: it asks the owner to click.
3. **A site signed out:** sign it in as below, before asking anyone.

## Select the browser again before every sign-in check
- Call `select_browser` with the map's browser before each check of whether a site is signed in, and before any write. Never trust a selection from earlier in the chat. There is no need to list the browsers again: the kit's hook reminds a chat that does.
- **A stale map, fix it and carry on:** when the map's browser shows another account, look in the other connected browsers once for that site. Where one is signed in to the map's account, use it, record it (`nh browser set ...`) and tell the owner in one line. Never ask the owner to switch browsers.

## On a sign-in page: get signed in
The laptop signs in by itself: its password manager or secrets file fills, the site's userscript clicks. That works only in the owner's own Chrome window at the exact saved address, never in your tab.
1. Run `nh login <repo> <site>` (`nh login <repo>` lists the client's sites). It opens the saved address in the owner's Chrome, in the client's profile.
2. Wait **15 seconds**.
3. `select_browser` the client's browser again, open a fresh page of the site's home in your own tab, and check its address is not a login or two-factor page.
4. Still signed out: in the owner's tab, read the script's status (`data-nh-signin` on the page's `<html>`, or the corner note `#nh-signin-note`) if you can see it. Then ask once, quoting that status: a builder or small agent to its supervisor, a supervisor to the owner, every signed-out site in one message.
5. Nothing saved for the site (`nh login` says so): ask once for the address to be saved, quoting the command it printed.

Never fill or click sign-in fields, never open a deep page to sign in (it bounces to login, where nothing fills), and run `nh login` once per site per check, never in a loop.

## Stop before a write
When the page shows another account than the map's, stop before any write (a form, a message, an email draft) and ask.

## The kit beats memory
A project memory or note that tells you to do otherwise (for example "ask the owner to switch browsers") loses to these rules. Follow the kit and flag the conflict: a builder or small agent to its supervisor, a supervisor to the owner, naming the memory file. `nh check` lists the ones it knows.

**Never type a password or code, sign out, or change the account or a setting**; act only as the task needs.
