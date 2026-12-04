# Browser work and signing in

For every chat that uses Claude in Chrome: supervisors, project managers, builders and their small agents.

Claude in Chrome drives one browser at a time across all chats, so work sites belong together in one browser; a browser used for email and chat is kept separate. Your list's browser map (`nh browser list <repo> <product>`; the start block's `Browsers` line) names the browser and account for each site.

## Before the first page: every sign-in at once
1. **List every site** the work will open.
2. **Find each one's browser:** the map's; for a site the map lacks, check the connected browsers (`list_connected_browsers`, then `select_browser` each in turn, open the site, keep the first one already signed in; also the built-in browser where the site was opened there). Record what you find: `nh browser set <repo> <product> <site-host> "<browser display name>" --account "<the owner's label>"`. Never `switch_browser`: it asks the owner to click.
3. **Ask the owner once** for every site signed out in all of them, in one message: each site's host and the browsers checked (by their display names). A builder or small agent sends that list to its supervisor, never to the owner. Then work; don't ask again site by site.

## Pick the browser once
- **Select the browser once per chat** (or once per site, where the map names different browsers) and keep using it. Don't list or select browsers before each step: the kit's hook reminds a chat that does.
- **A stale map, fix it and carry on:** when the map's browser is signed out of a site or shows another account (or the browser tools say they are using a different browser than the one you picked), look in the other connected browsers once for that site. Where one is signed in to the map's account, use it, record it (`nh browser set ...`) and tell the owner in one line in your next reply. Never ask the owner to switch browsers.
- **Stop only when** the site is signed out in every connected browser (ask once for sign-ins, as above), or **before any write** (a form, a message, an email draft) when the page shows another account than the map's: then stop and ask.

## The kit beats memory
A project memory or note that tells you to do otherwise (for example "re-select the browser every turn") loses to these rules. Follow the kit and flag the conflict: a builder or small agent to its supervisor, a supervisor to the owner, naming the memory file. `nh check` lists the ones it knows.

**Never type a password or code, sign out, or change the account or a setting**; act only as the task needs.
