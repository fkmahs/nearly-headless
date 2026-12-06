# NetSuite toolkit

Optional. For repos that work on a NetSuite account. Each repo keeps its own NetSuite credentials in its git-ignored `.env`; nothing about an account lives in nearly-headless. A repo uses this toolkit when its AGENTS.md says so.

| | |
|---|---|
| `query.py` | read-only SuiteQL over NetSuite's REST API; pages through the whole result and writes it to a CSV or JSON file |
| `sdf.py` | the SDF deploy tool: imports, validation, sandbox deploys under turns, production deploys from `main` behind the approval gates and a production compare. Settings come from the repo's `sdf.toml` |
| `signin.user.js` | a Chrome userscript that finishes NetSuite's sign-in once the password manager has filled it: Log In once, then the 6-digit code and Submit once; `nh login` installs it and opens an account's login page ([below](#sign-in-with-no-agent)) |
| `audit.md` | the production-readiness checklist: run it before a NetSuite change goes to production, and put its output in the PR |

## Setup (once per account)

In NetSuite, as an administrator:

1. **Turn on the features.** Setup > Company > Enable Features > SuiteCloud: *REST Web Services* and *Token-Based Authentication*.
2. **A role for queries.** Setup > Users/Roles > Manage Roles > New (or reuse one), with:
   - Setup: *Log in using Access Tokens* (Full) and *REST Web Services* (Full);
   - Reports: *SuiteAnalytics Workbook* (Edit) — SuiteQL needs it;
   - View on every record type you will query (Lists, Transactions, Setup), e.g. *Accounts*, *Subsidiaries*, *Find Transaction*. A query can only see what the role can see.
   Give that role to the user the token will act as.
3. **An integration record.** Setup > Integration > Manage Integrations > New: *Token-Based Authentication* on, *TBA: Authorization Flow* and *Authorization Code Grant* off. Save, and copy the **consumer key and secret** (shown once).
4. **An access token.** Setup > Users/Roles > Access Tokens > New: that integration, user and role. Save, and copy the **token ID and secret** (shown once).
5. **The account ID**: Setup > Company > Company Information, e.g. `1234567` (production) or `1234567_SB1` (a sandbox).

Put the five values in the password manager, then in the repo's `.env` (git-ignored; one `.env` in the main checkout serves its worktrees). One block per account, named by the `--env` you will pass:

```
NETSUITE_SB_ACCOUNT_ID=
NETSUITE_SB_CONSUMER_KEY=
NETSUITE_SB_CONSUMER_SECRET=
NETSUITE_SB_TOKEN_ID=
NETSUITE_SB_TOKEN_SECRET=

NETSUITE_PROD_ACCOUNT_ID=
NETSUITE_PROD_CONSUMER_KEY=
NETSUITE_PROD_CONSUMER_SECRET=
NETSUITE_PROD_TOKEN_ID=
NETSUITE_PROD_TOKEN_SECRET=
```

A repo whose `.env` already uses other names passes `--prefix`, e.g. `--prefix ACME_SB_`. `NETSUITE_ENV_FILE` points at a different `.env`.

Check it (shows which keys are set, never their values, and runs one tiny query):

```
py <nearly-headless>/toolkits/netsuite/query.py --env sb --check
```

## Opt in

Add to the repo's AGENTS.md:

```
## NetSuite
Query NetSuite with the kit's toolkit, from this repo's folder:
`py <nearly-headless>/toolkits/netsuite/query.py --env sb|prod "<SuiteQL>" --out <file>.csv|.json`
Credentials: NETSUITE_<ENV>_* in this repo's .env. Read-only; never print the values.
Before a NetSuite change goes to production, run <nearly-headless>/toolkits/netsuite/audit.md and put its output in the PR.
```

## Querying

```
py <nearly-headless>/toolkits/netsuite/query.py --env prod --file q.sql --out out/result.csv
```

- Run it from the repo's folder; it reads that repo's `.env`.
- `--out` writes CSV or JSON by its extension; without it, a table on screen. `--max-rows` stops early.
- Only one `SELECT`/`WITH` statement; anything else is refused.
- A result over several pages needs an `ORDER BY` on a unique key, or NetSuite may repeat or skip rows.
- NetSuite pages through at most 100,000 rows per query; split larger pulls with a `WHERE` on that key.
- When NetSuite is busy (HTTP 429) it waits and retries.

## Sign-in with no agent

**The rule for every sign-in script:** filling is always the owner's password manager, never an agent or a script; a script only clicks buttons, and agents stay out of sign-in. The one exception is the two-factor code: the password manager can't fill it on page load, so this script pastes the code the password manager itself copied (below). One click-only script per software, each built like this one. The other exception is a login the owner chose to keep in a local secrets file because no password manager fill works for it: the [Celigo sign-in](../celigo/README.md#sign-in-with-no-agent) fills from that file.

For a laptop whose password manager (Bitwarden, say) fills NetSuite's login page on page load and copies the account's 6-digit code to the clipboard as it does. The userscript `signin.user.js`, in Tampermonkey, does the two clicks that are left, inside Chrome, with no agent and no judgment:

- **login**: on the login page, once the email and password fields are both filled, it clicks Log In once.
- **fill-2fa**: on the two-factor page that follows (`/app/login/secure/loginchallenge/entry.nl`), it reads the clipboard; if that is exactly 6 digits, it puts it in the code field, ticks "Trust this device" if the page has it, and submits once.

Then it stops. No retries: if the clipboard isn't exactly 6 digits, the page shows an error, or the same step already ran in that tab in the last 2 minutes (a failed sign-in reloads the page), it does nothing and leaves the page to you, since repeated tries risk a lockout.
The one exception: it reloads an unfilled login page up to 3 times (the password manager's fill on page load is flaky); a reload submits nothing, and never happens after an error, after Log In was clicked, or on the two-factor page.

Each run says why it stopped, in plain words and with no secrets: a small note in the bottom right corner of the page for about 20 seconds (a click closes it), such as `nh sign-in: code not in clipboard, paste it yourself`, plus the same words in one console line and in the page's `data-nh-signin` attribute (on `<html>`). Fixed words and small counts only: never a field's value, the clipboard or the code.

On any signed-in NetSuite page it clears its marks for that tab, so signing out and back in (or a duplicated tab) starts fresh. A failed sign-in never reaches a signed-in page, so the marks still stop a loop.

What it never does: run anywhere but `https://netsuite.com` or a host ending in `.netsuite.com` (its `@match` lines, and again in its code by exact host suffix); read the password beyond checking the field isn't empty; keep, log, send or show the password or the code; read the clipboard on any page but the two-factor one; make a network call (`@grant none`, no `@connect`). It holds no account addresses or credentials: the password manager stays the only source.

**Copying it for another software**: keep its four parts and change only the page logic: the host guard (`allowed`, `@match` plus the same exact suffix check in code), the one-try marks (`doneRecently` / `markDone`, a time per step in the tab's sessionStorage), the reason line (`report`), and one function per page that only clicks. Its tests (`tests/test_signin.py`, `tests/signin_browser.js`) show what to check.

`nh login`:

| | |
|---|---|
| `nh login install` | opens the userscript's install page in Chrome; Tampermonkey shows Install (or Update) |
| `nh login <account>` | opens that account's login page in Chrome; the userscript does the rest |
| `nh login` | lists the accounts |

The accounts' login pages live only in this laptop's settings file (`~/.nearly-headless/settings.toml`), never in a repo; `nh login` opens only https NetSuite addresses:

```toml
[netsuite]
chrome_profile = "Default"   # optional: the Chrome profile folder the password manager is in

[netsuite.logins]
sb1 = "https://<account id>-sb1.app.netsuite.com/"
tstdrv = "https://system.netsuite.com/pages/customerlogin.jsp"
```

**Once per laptop**, in order:

1. Install Tampermonkey from the Chrome Web Store, if it isn't there.
2. In `chrome://extensions`, Tampermonkey's **Details**: turn on **Allow User Scripts** (Chrome 138 and later; in older Chrome, **Developer mode** at the top right of that page).
3. Run `nh login install` and click **Install** on Tampermonkey's page. It updates itself from this repo's `main` after that.
4. In Bitwarden: Settings > Autofill: **Autofill on page load** on for the NetSuite logins, and **Copy TOTP automatically** on (Additional options; on by default).
5. The first time the two-factor page opens on a NetSuite host, Chrome asks whether that site may **see text and images copied to the clipboard**: click **Allow**. Chrome remembers it per host (once for `system.netsuite.com`, once for each account's own host where a code is asked). If it was blocked: the padlock left of the address > Site settings > Clipboard > Allow.

Bitwarden can't fill the code itself on page load: its help says it does not fill a TOTP code on page load, only from the context menu, a keyboard shortcut or its inline menu, each a click or a key press. So the clipboard it fills is what the userscript reads, and Tampermonkey has no clipboard-reading API of its own (only `GM_setClipboard`), so it uses Chrome's own, with the permission above.

**Turning it off**: click the Tampermonkey icon and switch **nh: NetSuite sign-in** off (or remove it in Tampermonkey's dashboard). To take back the clipboard permission: Site settings > Clipboard > Block or Reset.

Tests: `py -m unittest toolkits/netsuite/tests/test_signin.py` checks its limits from its text and `nh login`; `node toolkits/netsuite/tests/signin_browser.js` runs it in a headless Chromium against fake login and two-factor pages (needs Node and Playwright; see the file).

## SDF deploys (`sdf.py`)

One deploy tool for every NetSuite SDF repo. The repo keeps a thin `tools/sdf.py` that loads this kit by path and calls `main(argv, root=<repo>)`, plus an `sdf.toml` at its root. Everything account-specific lives in `sdf.toml`; the kit holds no account names or IDs.

```toml
requires = "1.39.0"                  # oldest nearly-headless this repo needs; older refuses until `nh update`
own_folder = "/SuiteScripts/ACME/"   # File Cabinet folder `upload` may write without the replace flag
wrapper_env = "ACME_SDF_WRAPPER"     # set to 1 on every suitecloud call (suitecloud.config.js checks it)
reference = "reference/vendor"       # where `--reference` imports go (never deployed)
replace_in_place_flag = "replace-vendor"   # flag that lets `upload` overwrite a file outside own_folder
tool_files = ["tools/sdf.py", "sdf.toml"]  # main having newer commits on these refuses deploy/upload
entry = "py tools/sdf.py"            # how messages tell people to run it

[sb]
auth_id = "acme-sb"                  # SuiteCloud auth ID
domain = "1234567-sb1.app.netsuite.com"
env_prefix = "ACME_SB_"              # <prefix>ACCOUNT_ID in .env must match the auth ID's account

[prod]
auth_id = "acme-prod"
domain = "1234567.app.netsuite.com"
env_prefix = "ACME_PROD_"

[compare]
ignore = []                          # object fields that never count as a difference
```

`requires` and each env's `auth_id` and `env_prefix` are required: without them every command refuses. Every call also refuses when `.env` names no `<env_prefix>ACCOUNT_ID` (the main checkout's `.env` serves its worktrees, wherever they live).

What it keeps for every repo:
- `sb` or `prod` is always explicit, and the auth ID's account must match `.env`.
- Production deploys and uploads run only released code: the nearly-headless whose `nh` runs the gates, and the checkout holding this kit if that is another one, must have no changes in `toolkits/netsuite` or `wk` and be on the kit's `origin/main`.
- Deploy scope is picked by PR: a sandbox deploy sends what the branch changed since its merge-base with `origin/main`, under `nh turn` on those files; `release sb` puts main's version back and frees the turn.
- Production runs only on `main`, level with `origin/main`, after the merge, behind `nh gate release` and `nh gate approved`; it tags `prod-<date>-pr<N>` and checks release ancestry.
- **Sandbox first.** Every change that runs in NetSuite is proven in sandbox before production: each changed path run live there, with the proof posted on the PR as a comment whose first line is `Sandbox proof @ <sha>`, then what was run and seen. Automated tests are extra, never a substitute. Skipping sandbox needs the owner's PR comment `Approved by the owner: skip sandbox @ <sha>`, with the reason on the next line (`nh gate approved` decides who, as for the release approval). `<sha>` is the PR's head, the commit approved and merged. `deploy prod` and `upload prod` (and their dry run) refuse a PR with neither; sandbox deploys never need it.
- `upload` sends files only (no objects); imports take `--reference`; a Java agent maps `|` in File Cabinet names to `-` locally (needs JDK 21, cached under `%LOCALAPPDATA%\nearly-headless\sdf-pathfix`).

**Production compare.** Before `deploy prod` and `upload prod`, and in `--dryrun`, the kit imports production's copy of every item it would send, read-only, into a temporary checkout, and compares it with git:

| Production's copy | Result |
|---|---|
| same (files: bytes, line endings aside; objects: same meaning) | already live, no approval needed |
| an older version in `main`'s history | changed since: the approval must cover the PRs since that version |
| none (confirmed by a listing) | new: the approval must cover the PRs that made it |
| a version git never had | refused: "production holds a change git doesn't have", with a diff path |

An item the import leaves no copy of counts as new only when `object:list` or a `file:list` that shows files confirms production doesn't have it (a file in a new folder: the nearest parent folder's listing, with nothing under the new folder); otherwise the release stops ("could not import …; nothing was compared"). Objects are compared by meaning, but a row without a script ID (a role permission, a list value, a translation) that only production has is always a difference.

The approval is still `nh gate approved` on the released PR; other PRs and direct commits are covered by `Includes PR #K` / `Includes <sha>` lines on that comment. Sandbox needs no compare.

Opt in, in the repo's AGENTS.md:

```
- **SDF** (import, validate, deploy): only through `py tools/sdf.py` (the kit's NetSuite SDF kit, settings in `sdf.toml`), never raw `suitecloud` project commands.
```

Tests: `py -m unittest discover -s toolkits/netsuite/tests`.
