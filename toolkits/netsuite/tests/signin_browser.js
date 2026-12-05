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
  p.done = () => context.close();
  return p;
}

// The page logic with the host guard injected (the fake page's own host stands in for NetSuite's).
async function drive(p, guard = "() => true") {
  await p.evaluate(() => { window.__nhSigninTest = true; });
  await p.addScriptTag({content: SCRIPT});
  return p.evaluate(`window.__nhSignin.start(${guard})`);
}

// The userscript as Tampermonkey runs it: its own guard, starting by itself.
async function asInstalled(p, ms = 1500) {
  await p.addScriptTag({content: SCRIPT});
  await p.waitForTimeout(ms);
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

  await test("login: fields empty for 10 seconds, so no click", async () => {
    const p = await page(LOGIN_URL, LOGIN);
    assert.strictEqual(await drive(p), "fields still empty");
    assert.deepStrictEqual(await state(p), {submits: 0, reads: 0, code: undefined, trusted: undefined});
    await p.done();
  });

  await test("login: only the email filled, so no click", async () => {
    const p = await page(LOGIN_URL, LOGIN);
    await p.fill("#email", "someone@example.com");
    assert.strictEqual(await drive(p), "fields still empty");
    assert.strictEqual((await state(p)).submits, 0);
    await p.done();
  });

  await test("login: both fields filled, so Log In is clicked once and the clipboard is never read", async () => {
    const p = await page(LOGIN_URL, LOGIN, {clipboard: "123456"});
    await fill(p);
    assert.strictEqual(await drive(p), "clicked");
    await p.waitForTimeout(1000);
    const s = await state(p);
    assert.strictEqual(s.submits, 1);
    assert.strictEqual(s.reads, 0);
    await p.done();
  });

  await test("login: fields filled two seconds after load, so it waits and clicks once", async () => {
    const p = await page(LOGIN_URL, LOGIN);
    setTimeout(() => fill(p), 2000);
    assert.strictEqual(await drive(p), "clicked");
    assert.strictEqual((await state(p)).submits, 1);
    await p.done();
  });

  await test("login: the same tab again within 2 minutes (a failed sign-in reloads), so no second click", async () => {
    const p = await page(LOGIN_URL, LOGIN);
    await fill(p);
    assert.strictEqual(await drive(p), "clicked");
    await p.reload();
    await fill(p);
    assert.strictEqual(await drive(p), "left");
    assert.strictEqual((await state(p)).submits, 0);
    await p.done();
  });

  await test("login: an error on the page, so nothing is clicked", async () => {
    const p = await page(LOGIN_URL, LOGIN);
    await p.evaluate(() => {
      document.getElementById("msg").textContent = "You have entered an invalid email address or password.";
    });
    await fill(p);
    assert.strictEqual(await drive(p), "left");
    assert.strictEqual((await state(p)).submits, 0);
    await p.done();
  });

  for (const clip of ["12345", "1234567", "12 345", " 123456", "123456\n", "abc123", "", "123-456"]) {
    await test(`fill-2fa: clipboard ${JSON.stringify(clip)} is not exactly 6 digits, so nothing is filled or submitted`,
      async () => {
        const p = await page(TWO_FA_URL, twoFactor(), {clipboard: clip});
        assert.strictEqual(await drive(p), "left");
        assert.deepStrictEqual(await state(p), {submits: 0, reads: 1, code: "", trusted: false});
        await p.done();
      });
  }

  await test("fill-2fa: clipboard of 6 digits, so it fills the code, ticks trust and submits once", async () => {
    const p = await page(TWO_FA_URL, twoFactor(), {clipboard: "042137"});
    assert.strictEqual(await drive(p), "submitted");
    await p.waitForTimeout(1000);
    assert.deepStrictEqual(await state(p), {submits: 1, reads: 1, code: "042137", trusted: true});
    await p.done();
  });

  await test("fill-2fa: a styled trust box (box hidden, label shown) is ticked through its label", async () => {
    const p = await page(TWO_FA_URL, twoFactor({styled: true}), {clipboard: "042137"});
    assert.strictEqual(await drive(p), "submitted");
    assert.deepStrictEqual(await state(p), {submits: 1, reads: 1, code: "042137", trusted: true});
    await p.done();
  });

  await test("fill-2fa: an error on the page, so the clipboard isn't read and nothing is submitted", async () => {
    const p = await page(TWO_FA_URL, twoFactor({error: "The code you entered is incorrect."}), {clipboard: "042137"});
    assert.strictEqual(await drive(p), "left");
    assert.deepStrictEqual(await state(p), {submits: 0, reads: 0, code: "", trusted: false});
    await p.done();
  });

  await test("fill-2fa: the same tab again within 2 minutes, so no second read or submit", async () => {
    const p = await page(TWO_FA_URL, twoFactor(), {clipboard: "042137"});
    assert.strictEqual(await drive(p), "submitted");
    await p.reload();
    await p.evaluate(() => { window.__reads = 0; });
    assert.strictEqual(await drive(p), "left");
    assert.strictEqual((await state(p)).submits, 0);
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
