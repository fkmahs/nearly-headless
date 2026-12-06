// The sign-in userscript in a real headless Chromium, against fake NetSuite login and two-factor pages. No request
// leaves the browser: every page is served by the test itself, and any other request fails the run.
//   node toolkits/netsuite/tests/signin_browser.js
// Needs Node and Playwright (`npm i playwright-core` anywhere on NODE_PATH); CHROMIUM=<chrome.exe> picks the browser
// when Playwright's own isn't installed.
"use strict";
const fs = require("fs");
const path = require("path");
const assert = require("assert");
const {chromium} = require("playwright-core");

const SCRIPT = fs.readFileSync(path.join(__dirname, "..", "signin.user.js"), "utf8");

const LOGIN = `<!doctype html><html><body><h1>Log in</h1>
<div id="msg" class="error-message"></div>
<form id="f" onsubmit="event.preventDefault(); window.__submits++;">
  <label for="email">Email address</label><input id="email" name="email" type="email">
  <label for="password">Password</label><input id="password" name="password" type="password">
  <button id="login-submit" type="submit">Log In</button>
</form>
<a href="#">Forgot your password?</a>
<script>window.__submits = 0;</script></body></html>`;

// NetSuite's own ids are generated, so the field is found by its label; the trust box is a styled one with the box
// itself hidden (variant "styled") or a plain one.
function twoFactor({styled = false, error = ""} = {}) {
  const trust = styled
    ? `<input id="t1" type="checkbox" style="display:none"><label for="t1">Trust this device for 30 days</label>`
    : `<label><input id="t1" type="checkbox"> Trust this device for 30 days</label>`;
  return `<!doctype html><html><body><h1>Logging in to Example</h1>
<p>Enter the verification code from your authenticator app.</p>
${error ? `<div role="alert">${error}</div>` : ""}
<form onsubmit="event.preventDefault(); window.__submits++;">
  <label for="uif56">Verification Code</label><input id="uif56" type="text" maxlength="6">
  ${trust}
  <input type="submit" value="Submit">
  <a href="#">Use a backup code</a>
</form>
<script>window.__submits = 0;</script></body></html>`;
}

// The real two-factor page sits at /app/login/secure/loginchallenge/entry.nl; its markup isn't public, so these
// variants cover what such a page may hold: a masked or numeric code field with no "code" label, a Submit or
// Verify button, a field wrapper whose class says "error", an empty error slot, a hidden error, and "failed" in
// text outside the form.
function challenge({field = '<input id="uif56" type="password" maxlength="6" autocomplete="off">', go = "Submit",
  extra = "", inForm = ""} = {}) {
  return `<!doctype html><html><body><h1>Logging in to Example</h1>
<div class="uir-message error-message"></div>
<div class="error" style="display:none">Invalid code</div>
<form onsubmit="event.preventDefault(); window.__submits++;">
  <div class="uir-field-wrapper has-error">${field}</div>
  <label><input id="t1" type="checkbox"> Trust this device for 30 days</label>
  ${inForm}
  <button type="submit">${go}</button>
</form>
${extra}
<p>Login failed before? Contact your administrator.</p>
<script>window.__submits = 0;</script></body></html>`;
}

let browser;
let failures = 0;
const results = [];

async function page(url, html, {clipboard = null} = {}) {
  const context = await browser.newContext();
  const origin = new URL(url).origin;
  await context.grantPermissions(["clipboard-read", "clipboard-write"], {origin});
  const requests = [];
  await context.route("**/*", (route) => {
    const u = route.request().url();
    if (u === url) {
      return route.fulfill({status: 200, contentType: "text/html", body: html});
    }
    requests.push(u);
    return route.abort();
  });
  const p = await context.newPage();
  await p.goto(url);
  await p.evaluate(() => {  // count clipboard reads
    window.__reads = 0;
    if (!navigator.clipboard) {
      return;  // an http page has no clipboard at all
    }
    const read = navigator.clipboard.readText.bind(navigator.clipboard);
    navigator.clipboard.readText = () => { window.__reads++; return read(); };
  });
  if (clipboard !== null) {
    await p.evaluate((t) => navigator.clipboard.writeText(t), clipboard);
  }
  p.requests = requests;
  p.clip = clipboard;
  p.logs = [];
  p.on("console", (m) => p.logs.push(m.text()));
  p.done = () => context.close();
  return p;
}

// The page logic with the host guard injected (the fake page's own host stands in for NetSuite's).
async function drive(p, guard = "() => true") {
  await p.evaluate(() => { window.__nhSigninTest = true; });
  await p.addScriptTag({content: SCRIPT});
  const why = await p.evaluate(`window.__nhSignin.start(${guard})`);
  await p.waitForTimeout(100);  // console lines arrive a moment later
  const said = await p.evaluate(() => document.documentElement.dataset.nhSignin);
  if (why !== "not here") {
    assert.strictEqual(said, why, "the page attribute says why");
    assert.ok(p.logs.includes(`nh signin: ${why}`), "one console line says why");
  }
  safe(p);
  return why;
}

// What the script says never holds the clipboard, the code or any run of digits (only small counts).
function safe(p) {
  for (const line of p.logs.filter((l) => l.startsWith("nh signin")).concat(p.lastSaid || [])) {
    assert.ok(!/\d{2,}/.test(line), `no digits in: ${line}`);
    if (p.clip) {
      assert.ok(!line.includes(p.clip), "the clipboard is never said");
    }
  }
}

// The userscript as Tampermonkey runs it: its own guard, starting by itself.
async function asInstalled(p, ms = 1500) {
  await p.addScriptTag({content: SCRIPT});
  await p.waitForTimeout(ms);
  p.lastSaid = [await p.evaluate(() => document.documentElement.dataset.nhSignin || "")];
  safe(p);
  return p.lastSaid[0];
}

const fill = (p) => p.evaluate(() => {  // what the password manager does on page load
  for (const [id, v] of [["email", "someone@example.com"], ["password", "not-a-real-password"]]) {
    const el = document.getElementById(id);
    el.value = v;
    el.dispatchEvent(new Event("input", {bubbles: true}));
  }
});
const state = (p) => p.evaluate(() => ({
  submits: window.__submits, reads: window.__reads,
  code: (document.getElementById("uif56") || {}).value, trusted: (document.getElementById("t1") || {}).checked,
}));

// A login page like NetSuite's: Log In disabled until both fields hold something. The page plays the password
// manager itself: from load number fillOn on, it fills the fields half a second after loading (only the email with
// emailOnly). Loads and submits are counted across reloads in the tab's own storage.
function loginPage({fillOn = 0, emailOnly = false, error = ""} = {}) {
  return `<!doctype html><html><body><h1>Log in</h1>
<div id="msg" class="error-message">${error}</div>
<form id="f" onsubmit="event.preventDefault(); sessionStorage.setItem('submits', Number(sessionStorage.getItem('submits') || 0) + 1);">
  <label for="email">Email address</label><input id="email" name="email" type="email">
  <label for="password">Password</label><input id="password" name="password" type="password">
  <button id="login-submit" type="submit" disabled>Log In</button>
</form>
<script>
  const b = document.getElementById("login-submit");
  const email = document.getElementById("email");
  const password = document.getElementById("password");
  document.getElementById("f").addEventListener("input", () => { b.disabled = !(email.value && password.value); });
  const n = Number(sessionStorage.getItem("loads") || 0) + 1;
  sessionStorage.setItem("loads", n);
  if (${fillOn} && n >= ${fillOn}) {
    setTimeout(() => {
      email.value = "someone@example.com";
      if (!${emailOnly}) { password.value = "not-a-real-password"; }
      email.dispatchEvent(new Event("input", {bubbles: true}));
    }, 500);
  }
</script></body></html>`;
}

// The userscript as installed, run on every load of one tab (reloads included) once the page is parsed. Returns how
// often the page was loaded, what the script said in the console and in the page at the end, and the submits.
async function loads(html, ms = 48000, before = null, url = LOGIN_URL) {
  const context = await browser.newContext();
  let hits = 0;
  await context.route("**/*", (route) => {
    if (route.request().url() === url) {
      hits++;
      return route.fulfill({status: 200, contentType: "text/html", body: html});
    }
    return route.abort();
  });
  if (before) {
    await context.addInitScript(before);
  }
  await context.addInitScript({content: `addEventListener("DOMContentLoaded", () => {\n${SCRIPT}\n});`});
  const p = await context.newPage();
  const logs = [];
  p.on("console", (m) => logs.push(m.text()));
  await p.goto(url);
  await p.waitForTimeout(ms);
  const [said, submits] = await p.evaluate(() => [document.documentElement.dataset.nhSignin || "",
    Number(sessionStorage.getItem("submits") || window.__submits || 0)]);
  await context.close();
  const lines = logs.filter((l) => l.startsWith("nh signin"));
  safe({logs: lines, lastSaid: [said]});
  return {hits, said, submits, lines};
}

async function test(name, fn) {
  try {
    await fn();
    results.push(`passed  ${name}`);
  } catch (e) {
    failures++;
    results.push(`FAILED  ${name}: ${e.message}`);
  }
}

const HOST = "https://system.netsuite.com";
const LOGIN_URL = `${HOST}/pages/customerlogin.jsp`;
const TWO_FA_URL = `${HOST}/app/login/secure/twofactor.nl`;
const CHALLENGE_URL = "https://1234567.app.netsuite.com/app/login/secure/loginchallenge/entry.nl?src_dc=x&whence=";

(async () => {
  browser = await chromium.launch({executablePath: process.env.CHROMIUM || undefined});

  await test("host guard: only https netsuite.com and *.netsuite.com", async () => {
    const p = await page("https://fake.test/login", "<html><body></body></html>");
    await p.evaluate(() => { window.__nhSigninTest = true; });
    await p.addScriptTag({content: SCRIPT});
    const cases = [
      ["https:", "netsuite.com", true], ["https:", "system.netsuite.com", true],
      ["https:", "1234567.app.netsuite.com", true], ["https:", "1234567-SB1.APP.NETSUITE.COM", true],
      ["http:", "system.netsuite.com", false], ["https:", "netsuite.com.evil.test", false],
      ["https:", "evilnetsuite.com", false], ["https:", "netsuite.co", false], ["https:", "xnetsuite.com", false],
      ["https:", "system.netsuite.com.", false], ["https:", "", false], ["file:", "", false],
      ["https:", "netsuite.com.evil.test/x.netsuite.com", false],
    ];
    for (const [proto, host, want] of cases) {
      const got = await p.evaluate(([a, b]) => window.__nhSignin.allowed(a, b), [proto, host]);
      assert.strictEqual(got, want, `${proto}//${host}`);
    }
    await p.done();
  });

  // Reloading an unfilled login page: each load waits 10 seconds, so these run side by side.
  await Promise.all([
    test("reload: a login page that stays empty reloads exactly 3 times, then stops and says why", async () => {
      const r = await loads(loginPage());
      assert.strictEqual(r.hits, 4, "the first load and 3 reloads");
      assert.deepStrictEqual(r.lines, ["(reload 1 of 3)", "(reload 2 of 3)", "(reload 3 of 3)", ", gave up after 3 reloads"]
        .map((t) => `nh signin: login left: fields still empty${t.startsWith(",") ? "" : " "}${t}`));
      assert.strictEqual(r.said, "login left: fields still empty, gave up after 3 reloads");
      assert.strictEqual(r.submits, 0);
    }),
    test("reload: only the email filled also reloads, and the same 3 times", async () => {
      const r = await loads(loginPage({fillOn: 1, emailOnly: true}));
      assert.strictEqual(r.hits, 4);
      assert.strictEqual(r.said, "login left: fields still empty, gave up after 3 reloads");
      assert.strictEqual(r.submits, 0);
    }),
    test("reload: filled on the 2nd load, so Log In is clicked once and nothing reloads after", async () => {
      const r = await loads(loginPage({fillOn: 2}), 30000);
      assert.strictEqual(r.hits, 2);
      assert.deepStrictEqual(r.lines, ["nh signin: login left: fields still empty (reload 1 of 3)",
        "nh signin: login clicked"]);
      assert.strictEqual(r.submits, 1);
    }),
    test("reload: an error on the page, so no reload and no click", async () => {
      const r = await loads(loginPage({error: "Invalid email or password"}), 15000);
      assert.strictEqual(r.hits, 1);
      assert.strictEqual(r.said, "login left: error message on page");
      assert.strictEqual(r.submits, 0);
    }),
    test("reload: after Log In was clicked in this tab, an empty login page never reloads", async () => {
      const r = await loads(loginPage(), 15000, () => sessionStorage.setItem("nh-signin-login", String(Date.now())));
      assert.strictEqual(r.hits, 1);
      assert.strictEqual(r.said, "login left: already done in this tab");
    }),
    test("reload: the two-factor page never reloads, even with no code field found", async () => {
      const r = await loads(challenge({field: ""}), 15000, null, CHALLENGE_URL);
      assert.strictEqual(r.hits, 1);
      assert.strictEqual(r.said, "2fa left: no code field (0 inputs, 0 code-like)");
      assert.strictEqual(r.submits, 0);
    }),
    test("reload: filled but the Log In button stays disabled, so no click and no reload", async () => {
      const html = loginPage({fillOn: 1}).replace("b.disabled = !(", "b.disabled = true || !(");
      const r = await loads(html, 15000);
      assert.strictEqual(r.hits, 1);
      assert.strictEqual(r.said, "login left: Log In button stays disabled");
      assert.strictEqual(r.submits, 0);
    }),
  ]);

  await test("login: both fields filled, so Log In is clicked once and the clipboard is never read", async () => {
    const p = await page(LOGIN_URL, LOGIN, {clipboard: "123456"});
    await fill(p);
    assert.strictEqual(await drive(p), "login clicked");
    await p.waitForTimeout(1000);
    const s = await state(p);
    assert.strictEqual(s.submits, 1);
    assert.strictEqual(s.reads, 0);
    await p.done();
  });

  await test("login: fields filled two seconds after load, so it waits and clicks once", async () => {
    const p = await page(LOGIN_URL, LOGIN);
    setTimeout(() => fill(p), 2000);
    assert.strictEqual(await drive(p), "login clicked");
    assert.strictEqual((await state(p)).submits, 1);
    await p.done();
  });

  await test("login: the same tab again within 2 minutes (a failed sign-in reloads), so no second click", async () => {
    const p = await page(LOGIN_URL, LOGIN);
    await fill(p);
    assert.strictEqual(await drive(p), "login clicked");
    await p.reload();
    await fill(p);
    assert.strictEqual(await drive(p), "login left: already done in this tab");
    assert.strictEqual((await state(p)).submits, 0);
    await p.done();
  });

  await test("login: an error on the page, so nothing is clicked", async () => {
    const p = await page(LOGIN_URL, LOGIN);
    await p.evaluate(() => {
      document.getElementById("msg").textContent = "You have entered an invalid email address or password.";
    });
    await fill(p);
    assert.strictEqual(await drive(p), "login left: error message on page");
    assert.strictEqual((await state(p)).submits, 0);
    await p.done();
  });

  for (const clip of ["12345", "1234567", "12 345", " 123456", "123456\n", "abc123", "", "123-456"]) {
    await test(`fill-2fa: clipboard ${JSON.stringify(clip)} is not exactly 6 digits, so nothing is filled or submitted`,
      async () => {
        const p = await page(TWO_FA_URL, twoFactor(), {clipboard: clip});
        assert.strictEqual(await drive(p), "2fa left: clipboard is not 6 digits");
        assert.deepStrictEqual(await state(p), {submits: 0, reads: 1, code: "", trusted: false});
        await p.done();
      });
  }

  await test("fill-2fa: clipboard of 6 digits, so it fills the code, ticks trust and submits once", async () => {
    const p = await page(TWO_FA_URL, twoFactor(), {clipboard: "042137"});
    assert.strictEqual(await drive(p), "2fa submitted");
    await p.waitForTimeout(1000);
    assert.deepStrictEqual(await state(p), {submits: 1, reads: 1, code: "042137", trusted: true});
    await p.done();
  });

  await test("fill-2fa: a styled trust box (box hidden, label shown) is ticked through its label", async () => {
    const p = await page(TWO_FA_URL, twoFactor({styled: true}), {clipboard: "042137"});
    assert.strictEqual(await drive(p), "2fa submitted");
    assert.deepStrictEqual(await state(p), {submits: 1, reads: 1, code: "042137", trusted: true});
    await p.done();
  });

  await test("fill-2fa: an error on the page, so the clipboard isn't read and nothing is submitted", async () => {
    const p = await page(TWO_FA_URL, twoFactor({error: "The code you entered is incorrect."}), {clipboard: "042137"});
    assert.strictEqual(await drive(p), "2fa left: error message on page");
    assert.deepStrictEqual(await state(p), {submits: 0, reads: 0, code: "", trusted: false});
    await p.done();
  });

  await test("fill-2fa: the same tab again within 2 minutes, so no second read or submit", async () => {
    const p = await page(TWO_FA_URL, twoFactor(), {clipboard: "042137"});
    assert.strictEqual(await drive(p), "2fa submitted");
    await p.reload();
    await p.evaluate(() => { window.__reads = 0; });
    assert.strictEqual(await drive(p), "2fa left: already done in this tab");
    assert.strictEqual((await state(p)).submits, 0);
    await p.done();
  });

  await test("challenge page: a masked code field with no label, a Submit button, harmless error-ish markup: submits",
    async () => {
      const p = await page(CHALLENGE_URL, challenge(), {clipboard: "987654"});
      assert.strictEqual(await drive(p), "2fa submitted");
      assert.deepStrictEqual(await state(p), {submits: 1, reads: 1, code: "987654", trusted: true});
      await p.done();
    });

  await test("challenge page: a numeric field and a Verify button: submits", async () => {
    const p = await page(CHALLENGE_URL, challenge({field: '<input id="uif56" type="tel" inputmode="numeric">',
      go: "Verify"}), {clipboard: "987654"});
    assert.strictEqual(await drive(p), "2fa submitted");
    assert.strictEqual((await state(p)).submits, 1);
    await p.done();
  });

  await test("challenge page: a button with other words is still the form's one submit button", async () => {
    const p = await page(CHALLENGE_URL, challenge({go: "Go"}), {clipboard: "987654"});
    assert.strictEqual(await drive(p), "2fa submitted");
    await p.done();
  });

  await test("challenge page: two unlabelled fields, so it says why and does nothing", async () => {
    const two = '<input type="text"><input type="text">';
    const p = await page(CHALLENGE_URL, challenge({field: two}), {clipboard: "987654"});
    assert.strictEqual(await drive(p), "2fa left: no code field (2 inputs, 0 code-like)");
    assert.strictEqual((await state(p)).reads, 0);
    await p.done();
  });

  await test("challenge page: an error in the form, so the clipboard isn't read", async () => {
    const p = await page(CHALLENGE_URL, challenge({inForm: "<span>The code is incorrect.</span>"}),
      {clipboard: "987654"});
    assert.strictEqual(await drive(p), "2fa left: error words in the form");
    assert.deepStrictEqual(await state(p), {submits: 0, reads: 0, code: "", trusted: false});
    await p.done();
  });

  await test("challenge page: a visible alert, so the clipboard isn't read", async () => {
    const p = await page(CHALLENGE_URL, challenge({extra: '<div role="alert">Too many attempts.</div>'}),
      {clipboard: "987654"});
    assert.strictEqual(await drive(p), "2fa left: error message on page");
    assert.strictEqual((await state(p)).reads, 0);
    await p.done();
  });

  for (const clip of ["98765", "9876543", "98 7654", "abcdef"]) {
    await test(`challenge page: clipboard ${JSON.stringify(clip)}: says why, never the clipboard`, async () => {
      const p = await page(CHALLENGE_URL, challenge(), {clipboard: clip});
      assert.strictEqual(await drive(p), "2fa left: clipboard is not 6 digits");
      assert.strictEqual((await state(p)).code, "");
      await p.done();
    });
  }

  // The real page's markup as read in a live run (no values): a tel field with a placeholder, a type=button Submit
  // with an id and aria-label outside any form, a Backup codes button, account-switcher buttons, no trust box.
  const REAL = `<!doctype html><html><head><title>Two-factor login challenge</title></head><body>
<div><button type="button">Example Company A (Production)</button><button type="button">Example Company B</button></div>
<div><span>Enter the code from your authenticator app</span>
  <input type="tel" id="uif60_input" placeholder="6-digit code">
  <button type="button" id="uif74" aria-label="Submit" onclick="window.__submits++">Submit</button>
  <button type="button" aria-label="Backup codes">Backup codes</button></div>
<span aria-label="OGL Widget">.</span>
<script>window.__submits = 0;</script></body></html>`;
  const realState = (p) => p.evaluate(() => ({submits: window.__submits, reads: window.__reads,
    code: document.getElementById("uif60_input").value}));

  await test("challenge page as read live: type=button Submit outside a form, no trust box: submits once", async () => {
    const p = await page(CHALLENGE_URL, REAL, {clipboard: "987654"});
    assert.strictEqual(await drive(p), "2fa submitted (no trust box)");
    assert.deepStrictEqual(await realState(p), {submits: 1, reads: 1, code: "987654"});
    await p.done();
  });

  await test("as installed: the page as read live submits once", async () => {
    const p = await page(CHALLENGE_URL, REAL, {clipboard: "987654"});
    assert.strictEqual(await asInstalled(p), "2fa submitted (no trust box)");
    assert.strictEqual((await realState(p)).submits, 1);
    await p.done();
  });

  await test("login: a Log In button found by its text even with an id of its own", async () => {
    const html = LOGIN.replace('<button id="login-submit" type="submit">Log In</button>',
      '<button id="uif12" type="submit" aria-label="Log In">Log In</button>');
    const p = await page(LOGIN_URL, html);
    await fill(p);
    assert.strictEqual(await drive(p), "login clicked");
    assert.strictEqual((await state(p)).submits, 1);
    await p.done();
  });

  await test("as installed: the challenge page submits once and says so in the page", async () => {
    const p = await page(CHALLENGE_URL, challenge(), {clipboard: "987654"});
    assert.strictEqual(await asInstalled(p), "2fa submitted");
    assert.strictEqual((await state(p)).submits, 1);
    await p.done();
  });

  await test("a page outside a sign-in path does nothing", async () => {
    const p = await page(`${HOST}/app/center/card.nl`, LOGIN);
    await fill(p);
    assert.strictEqual(await drive(p), "not here");
    assert.strictEqual((await state(p)).submits, 0);
    await p.done();
  });

  // The script as installed, with its own guard, on pages served at these addresses inside the browser.
  for (const [url, want] of [
    [LOGIN_URL, 1], ["https://1234567-sb1.app.netsuite.com/pages/customerlogin.jsp", 1],
    ["http://system.netsuite.com/pages/customerlogin.jsp", 0],
    ["https://netsuite.com.evil.test/pages/customerlogin.jsp", 0],
    ["https://evilnetsuite.com/pages/customerlogin.jsp", 0],
    ["https://system.netsuite.com.evil.test/pages/customerlogin.jsp", 0],
  ]) {
    await test(`as installed: ${url} ${want ? "clicks once" : "does nothing"}`, async () => {
      const p = await page(url, LOGIN);
      await fill(p);
      await asInstalled(p);
      assert.strictEqual((await state(p)).submits, want);
      assert.deepStrictEqual(p.requests.filter((u) => !u.endsWith("/favicon.ico")), [], "no other request");
      await p.done();
    });
  }

  for (const [url, want] of [[TWO_FA_URL, 1], ["http://system.netsuite.com/app/login/secure/twofactor.nl", 0],
    ["https://evilnetsuite.com/app/login/secure/twofactor.nl", 0]]) {
    await test(`as installed: two-factor page at ${url} ${want ? "submits once" : "reads nothing"}`, async () => {
      const p = await page(url, twoFactor(), {clipboard: url.startsWith("https:") ? "042137" : null});
      await asInstalled(p);
      const s = await state(p);
      assert.strictEqual(s.submits, want);
      assert.strictEqual(s.reads, want);
      await p.done();
    });
  }

  await browser.close();
  console.log(results.join("\n"));
  console.log(`\n${results.length - failures} passed, ${failures} failed`);
  process.exit(failures ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
