# Signing in to work sites

Signing in to work sites with no agent: a small script in the browser clicks the buttons, the laptop fills in the secrets. Each site's own details are in its toolkit: [NetSuite](../toolkits/netsuite/README.md#sign-in-with-no-agent), [Celigo](../toolkits/celigo/README.md#sign-in-with-no-agent).

## The rule

- **Filling in** names, passwords and codes is the laptop's job: its password manager, or a local secrets file.
- **Clicking** the buttons is the script's job.
- **Agents** only open a site's saved sign-in address with `nh login`; they never fill or click.

The password manager fills only in the owner's own Chrome window, and only at the exact address it has saved: never in an agent's tab, never after a redirect to the login page or a refresh. So each client's sign-in addresses are saved on the laptop, and `nh login` opens them there.

## How agents get signed in

1. Before every sign-in check, Claude reselects the client's browser because Claude chats share one selection. Codex uses the mapped Chrome profile.
2. On a sign-in page it runs `nh login <repo> <site>`: the saved address opens in the owner's Chrome, in the client's profile; the laptop fills, the script clicks (about 5 seconds).
3. Wait 15 seconds and repeat step 1. Either app opens the site's home page afresh in its own tab and checks for a login or two-factor address.
4. Still signed out? Only Claude may read the script's status (`data-nh-signin` on the page's `<html>` or the corner note). Codex never opens the owner's tab. Ask once through the supervisor, quoting any available status.

Agents never open deep pages to sign in: those bounce to the login page, where nothing fills.

## Two paths

**Path A: the password manager can fill the page** (NetSuite). The password manager fills the email and password when the page loads; the script clicks Log In once. On the two-factor page the password manager has already copied the code; the script pastes it and submits once.

**Path B: the password manager can't fill the page** (Celigo: its two-step form defeats fill on page load). The script fills the email and password from a secrets file on that laptop, and clicks.

## Safety limits, every site

- Runs only on https pages of the site's exact host names.
- One try per step; a limited number of reloads or sign-ins per tab, so it can never loop.
- Stops as soon as the page shows any error, and leaves the page to you.
- Makes no network calls.
- Never shows or logs a name, password or code.
- Says what it did in a small note in the page's bottom right corner, in plain words.

## Set up a new laptop

1. Install **Tampermonkey** in Chrome, from the Chrome Web Store.
2. In `chrome://extensions`, Tampermonkey's **Details**: turn on **Allow User Scripts** and **Allow access to file URLs**.
3. In the laptop's password manager, for the sites on Path A: turn on **fill on page load**, and **copy the two-factor code automatically**.
4. Run `nh login install` and click **Install** (NetSuite).
5. Run `nh login install celigo` and click **Install** (Celigo).
6. Open `~/.nearly-headless/secrets/celigo.env` in an editor, fill it in yourself and save.
7. The first time a two-factor page opens, Chrome asks to let the site see the clipboard: click **Allow**.
8. Save each client's sign-in addresses and Chrome profile, once per site:
   ```
   nh login save <repo> netsuite "https://example.app.netsuite.com/app/center/card.nl" --profile "Profile 2"
   nh login save <repo> netsuite-sb1 "https://example-sb1.app.netsuite.com/app/center/card.nl"
   nh login save <repo> celigo "https://<the site's sign-in address>"
   ```
   `<repo>` is the client's repo name in the settings. Each address is the exact one the password manager has saved (for NetSuite, the account's home page). `--profile` is the client's Chrome profile folder, the last part of **Profile Path** in `chrome://version`, needed only the first time for each client. `nh login <repo>` lists them, `nh login <repo> <site>` opens one, `nh login remove <repo> <site>` forgets one. They live in `~/.nearly-headless/signins.toml`, never in a repo.

## Add a new site

1. Open the site's sign-in page with the password manager set to fill on page load. If it fills every field, use **Path A**; if not, **Path B**.
2. Copy the script of the same path (`toolkits/netsuite/signin.user.js` or `toolkits/celigo/signin.user.js`) into the new site's toolkit, and change only the host names and the page steps. Keep its safety parts as they are.
3. Copy its tests too, and point them at a fake page of the new site.

## Turning it off

- **A script:** click the Tampermonkey icon and switch it off, or remove it in Tampermonkey's dashboard.
- **A password on the laptop (Path B):** delete that site's file in `~/.nearly-headless/secrets/`, and remove the script so Tampermonkey's own copy goes too.

## Where secrets live

- In `~/.nearly-headless/secrets/` on each laptop, one file per site, readable only by you.
- Never in any repo (the kit's or a client's), and never synced. Client repos hold neither the file nor its path.
- Each laptop fills its own: on a new laptop, `nh login install celigo` creates the empty file, and you fill it in.
