# Signing in to work sites

Signing in to work sites with no agent: a small script in the browser clicks the buttons, the laptop fills in the secrets. Each site's own details are in its toolkit: [NetSuite](../toolkits/netsuite/README.md#sign-in-with-no-agent), [Celigo](../toolkits/celigo/README.md#sign-in-with-no-agent).

## The rule

- **Filling in** names, passwords and codes is the laptop's job: its password manager, or a local secrets file.
- **Clicking** the buttons is the script's job.
- **Agents stay out of sign-in** entirely.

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
