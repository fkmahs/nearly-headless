# Celigo toolkit

Optional. For a laptop that signs in to Celigo's integrator.io with an email and password. A repo uses this toolkit when its AGENTS.md says so.

| | |
|---|---|
| `signin.user.js` | the template of a Chrome userscript that signs in to integrator.io from a secrets file on this laptop: the email and Continue once, the password and Sign in once; `nh login install celigo` writes the installed copy ([below](#sign-in-with-no-agent)) |

## Sign-in with no agent

integrator.io asks for the email, then the password, on two steps. A password manager's fill on page load can't do that, so this script fills both itself, from a secrets file on the laptop. The secrets file is the one exception to the kit's rule that filling is the password manager's job, for a login that can't be linked to a Google or SSO account: the email and password sit in a local file, outside the password manager, that any program running as you could read.

What it does, in Tampermonkey, on `https://integrator.io/signin` or `https://eu.integrator.io/signin`:

- **email**: fills the email (as typing would, so the page sees it) and clicks Continue once;
- **password**: fills the password and clicks Sign in once, whether the password step shows on the same page or a new one.

Then it stops. Each step is done at most once per tab within 2 minutes, never retried: an error on the page (a wrong password, a lock), a secrets file missing or not filled in, or a page it can't read clearly means it does nothing and leaves the page to you. On the two-factor page (`/mfa/verify`) it only says so: it never fills a code. integrator.io is a one-page app that can move to `/signin` without loading a page, so the script looks at the address once a second while an integrator.io tab is open. On any signed-in page it clears the tab's marks, so a later sign-out starts fresh; at most 3 sign-ins per tab in 10 minutes, so a sign-in that keeps bouncing back can't loop.

Each run says why it stopped, in fixed words: a note in the bottom right corner for about 20 seconds (a click closes it), such as `nh sign-in: filled the password, clicked Sign in`, plus one console line and the page's `data-nh-signin` attribute. Never the email, the password or anything from the file.

What it never does: run on any other host (exact names in its `@match` lines and again in its code; never http); make a network call (no `@connect`, no `GM_xmlhttpRequest`, no fetch); keep the email or password anywhere but in memory while the page is open (sessionStorage holds only the times a step was done); click any button but Continue, Next, Sign in or Log in (never "Sign in with Google").

### How it reads the file

The installed copy names the file with Tampermonkey's `@resource secrets file:///…/secrets/celigo.env` and reads it with `GM_getResourceText`, its only grant. Tampermonkey reads the file again each time the script runs, so a new password needs only a page load, not a reinstall. Tampermonkey also keeps the last copy it read in its own storage, inside the Chrome profile.

### The secrets file

`~/.nearly-headless/secrets/celigo.env`, beside the laptop's settings file and outside every repo:

```
CELIGO_EMAIL=
CELIGO_PASSWORD=
```

Plain `KEY=value` lines, no quotes; `#` starts a comment. `nh login install celigo` creates it with empty values only when it's missing, never overwrites it and never prints it (it says only whether every value is filled in). On Windows it limits the file to you (`icacls`: inheritance removed, only your account may open it); elsewhere it sets owner-only mode. Fill it in yourself, in an editor; agents stay out of it.

### `nh login install celigo`

Writes the userscript to `~/.nearly-headless/userscripts/celigo-signin.user.js`, from this template with the secrets file's place filled in, and opens it in Chrome for Tampermonkey to install. The repo holds only the template: no path, email or password is ever committed. The installed copy **never updates itself** from GitHub: after an `nh update` that changes the template, run `nh login install celigo` again and click Reinstall. `[celigo] chrome_profile = "Profile 2"` in the settings file picks the Chrome profile it opens in.

**Once per laptop**, in order:

1. Tampermonkey installed, with **Allow User Scripts** on (as for the [NetSuite sign-in](../netsuite/README.md#sign-in-with-no-agent)).
2. In `chrome://extensions`, Tampermonkey's **Details**: turn on **Allow access to file URLs**. Without it Tampermonkey can't read the secrets file or install from a local file.
3. Run `nh login install celigo`.
4. Open `~/.nearly-headless/secrets/celigo.env` in an editor and fill in the email and password. Save.
5. On the Tampermonkey page that opened, click **Install**. (If no page opened: Tampermonkey's dashboard > Utilities > Install from URL, with the `file:///` address `nh login install celigo` printed.)

**Live check**, once, with you watching: sign out of integrator.io (or open a private window with Tampermonkey allowed), go to `https://integrator.io/signin` (or `https://eu.integrator.io/signin`) and wait. It should fill the email, click Continue, fill the password and click Sign in, and the corner note says `nh sign-in: filled the password, clicked Sign in`. Any other note says where it stopped and why; send that line to your supervisor. The page's fields were read from integrator.io's public sign-in page; the password step was read from its public page code, not from a live sign-in.

**Turning it off**: click the Tampermonkey icon and switch **nh: integrator.io sign-in** off, or remove it in Tampermonkey's dashboard. To remove the password from the laptop, delete `~/.nearly-headless/secrets/celigo.env` (and remove the script, so Tampermonkey's own copy goes too).

Tests: `py -m unittest discover -s toolkits/celigo/tests` checks the template's limits from its text and `nh login install celigo`; `node toolkits/celigo/tests/signin_browser.js` runs it in a headless Chromium against a fake two-step sign-in app (needs Node and Playwright; see the file).
