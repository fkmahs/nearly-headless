# NetSuite toolkit

Optional. For repos that work on a NetSuite account. Each repo keeps its own NetSuite credentials in its git-ignored `.env`; nothing about an account lives in nearly-headless. A repo uses this toolkit when its AGENTS.md says so.

| | |
|---|---|
| `query.py` | read-only SuiteQL over NetSuite's REST API; pages through the whole result and writes it to a CSV or JSON file |
| `sdf.py` | the SDF deploy tool: imports, validation, sandbox deploys under turns, production deploys from `main` behind the approval gates and a production compare. Settings come from the repo's `sdf.toml` |
| `signin.user.js` | a Chrome userscript that finishes NetSuite's sign-in once the laptop's password manager has filled it: Log In once, then the 6-digit code and Submit once; `nh login` installs it and opens an account's login page ([below](#sign-in-with-no-agent)) |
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

NetSuite is **Path A** of the [sign-in guide](../../docs/signin.md): the rule, the safety limits shared by every site and the new-laptop checklist are there. This part keeps only what is NetSuite's own.

The laptop's password manager fills NetSuite's login page on page load and copies the account's 6-digit code to the clipboard as it does. The userscript `signin.user.js`, in Tampermonkey, does the two clicks that are left:

- **login**: on the login page, once the email and password fields are both filled, it clicks Log In once.
- **fill-2fa**: on the two-factor page that follows (`/app/login/secure/loginchallenge/entry.nl`), it reads the clipboard; if that is exactly 6 digits, it puts it in the code field, ticks "Trust this device" if the page has it, and submits once.

Then it stops. No retries: if the clipboard isn't exactly 6 digits, the page shows an error, or the same step already ran in that tab in the last 2 minutes (a failed sign-in reloads the page), it does nothing and leaves the page to you, since repeated tries risk a lockout.
The one exception: it reloads an unfilled login page up to 3 times (the password manager's fill on page load is flaky); a reload submits nothing, and never happens after an error, after Log In was clicked, or on the two-factor page.

Each run says why it stopped: the corner note for about 20 seconds (a click closes it), such as `nh sign-in: code not in clipboard, paste it yourself`, plus the same words in one console line and in the page's `data-nh-signin` attribute (on `<html>`). On any signed-in NetSuite page it clears its marks for that tab, so signing out and back in (or a duplicated tab) starts fresh.

It runs only on `https://netsuite.com` or a host ending in `.netsuite.com` (its `@match` lines, and again in its code); reads the password only to check the field isn't empty; reads the clipboard only on the two-factor page; and holds no account addresses or credentials. It updates itself from this repo's `main`.

The password manager can't fill the code itself on page load, only on a click or a key press, so the script reads the code it copied. Tampermonkey has no clipboard-reading API of its own, so the script uses Chrome's, which asks once per host: the first time the two-factor page opens, click **Allow** when Chrome asks to let the site see the clipboard (once for `system.netsuite.com`, once for each account's own host). If it was blocked: the padlock left of the address > Site settings > Clipboard > Allow; to take it back, Block or Reset there.

`nh login`:

| | |
|---|---|
| `nh login install` | opens the userscript's install page in Chrome; Tampermonkey shows Install (or Update) |
| `nh login save <repo> <site> <address> --profile "<folder>"` | saves a client's account address, e.g. `nh login save <repo> netsuite-sb1 "https://example-sb1.app.netsuite.com/app/center/card.nl" --profile "Profile 2"` |
| `nh login <repo> <site>` | opens it in the owner's Chrome, in the client's profile; the password manager fills, the userscript does the rest |
| `nh login <repo>` / `nh login` | lists the client's sites / every saved address |

Save the account's home page, the exact address the password manager has saved: it fills only there, not after a redirect to the login page. The addresses live only in `~/.nearly-headless/signins.toml` on this laptop, never in a repo ([the sign-in guide](../../docs/signin.md)). Older `[netsuite.logins]` entries in the settings file still open with `nh login <name>`, in `[netsuite] chrome_profile`.

**Turning it off**: click the Tampermonkey icon and switch **nh: NetSuite sign-in** off (or remove it in Tampermonkey's dashboard).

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
