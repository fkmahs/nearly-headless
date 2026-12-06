// integrator.io's sign-in userscript in a real headless Chromium, against a fake two-step sign-in app. No request
// leaves the browser: every page is served by the test itself, and any other request fails the run. Fake secrets only.
//   node toolkits/celigo/tests/signin_browser.js
// Needs Node and Playwright (`npm i playwright-core` anywhere on NODE_PATH); CHROMIUM=<chrome or headless shell .exe>
// picks the browser when Playwright's own isn't installed.
"use strict";
const fs = require("fs");
const path = require("path");
const assert = require("assert");
const {chromium} = require("playwright-core");

const SCRIPT = fs.readFileSync(path.join(__dirname, "..", "signin.user.js"), "utf8");
const EMAIL = "fake.user.q7@example.test";
const PASSWORD = "fake-Pa55word=x";
const SECRETS = `# fake\nCELIGO_EMAIL=${EMAIL}\nCELIGO_PASSWORD=${PASSWORD}\n`;
const HOME = "https://integrator.io";

// A fake integrator.io: one app for every address, drawn by its path like the real one-page app. /signin shows the
// email step; Continue reveals the password step on the same page ("same") or loads /signin/password ("separate").
// It keeps what was typed from input events only (as a React form does), records each submit through __record, and
// after the password goes to /home, to /mfa/verify, or shows an error ("after").
function app({mode = "same", after = "home", error = "", disabled = false, emailOnPassword = true} = {}) {
  const opts = JSON.stringify({mode, after, error, disabled, emailOnPassword});
  return `<!doctype html><html><head><title>Fake</title></head><body><div id="root"></div>
<button type="button" id="google">Sign in with Google</button>
<script>
const O = ${opts};
const typed = {email: "", password: ""};
function signInForm(step) {
  const root = document.getElementById("root");
  root.innerHTML = '<h3>Sign in</h3><div id="err">' + (O.error ? '<div role="alert">' + O.error + '</div>' : '') +
    '</div><form id="f" novalidate>' +
    (step === "email" || O.emailOnPassword ? '<label for="metaEmail">Email *</label><input id="metaEmail" type="email" autocomplete="username">' : '') +
    '<div id="pw" style="display:' + (step === "password" ? "block" : "none") + '"><label for="password">Password</label>' +
    '<input id="password" type="password" autocomplete="current-password"></div>' +
    '<button id="go" type="submit">' + (step === "email" ? "Continue" : "Sign in") + '</button></form>' +
    '<a href="/signup">Sign up</a>';
  const email = document.getElementById("metaEmail");
  const pw = document.getElementById("password");
  const go = document.getElementById("go");
  let now = step;
  const ready = () => { go.disabled = O.disabled && !(now === "email" ? typed.email : typed.password); };
  if (email) {
    if (step === "password") { email.value = sessionStorage.getItem("fake-email") || ""; email.disabled = true; }
    email.addEventListener("input", (e) => { typed.email = e.target.value; ready(); });
  }
  pw.addEventListener("input", (e) => { typed.password = e.target.value; ready(); });
  ready();
  document.getElementById("f").addEventListener("submit", (e) => {
    e.preventDefault();
    window.__record({path: location.pathname, step: now, email: typed.email, password: typed.password});
    if (now === "email") {
      sessionStorage.setItem("fake-email", "kept");
      if (O.mode === "separate") { location.href = "/signin/password"; return; }
      now = "password";
      document.getElementById("pw").style.display = "block";
      email.disabled = true;
      go.textContent = "Sign in";
      ready();
    } else if (O.after === "error") {
      document.getElementById("err").innerHTML = '<div role="alert">Invalid email or password</div>';
    } else {
      go_to(O.after === "mfa" ? "/mfa/verify" : "/home");
    }
  });
}
function draw() {
  const p = location.pathname;
  if (p === "/signin") { signInForm("email"); }
  else if (p === "/signin/password") { signInForm("password"); }
  else if (p === "/mfa/verify") { document.getElementById("root").innerHTML = '<h3>Verify</h3><form><label for="code">One-time passcode</label><input id="code" type="text"><button type="submit">Submit</button></form>'; }
  else { document.getElementById("root").innerHTML = '<h3>Home</h3>'; }
}
function go_to(p) { history.pushState({}, "", p); draw(); }
window.go_to = go_to;
draw();
</script></body></html>`;
}

let browser;
let failures = 0;
const results = [];

// Open url in a fresh context with the userscript as installed (its own host guard), the secrets file standing in
// for Tampermonkey's @resource, and `before` run in the page first.
async function open(url, {html = app(), secrets = SECRETS, before = null, ms = 2500} = {}) {
  const context = await browser.newContext();
  const records = [];
  const stray = [];
  await context.exposeBinding("__record", (src, r) => { records.push(r); });
  await context.route("**/*", (route) => {
    const u = new URL(route.request().url());
    if (route.request().resourceType() === "document") {
      return route.fulfill({status: 200, contentType: "text/html", body: html});
    }
    if (u.pathname !== "/favicon.ico") {
      stray.push(u.href);
    }
    return route.abort();
  });
  const read = secrets === "MISSING" ? "() => { throw new Error('no file'); }" : `() => ${JSON.stringify(secrets)}`;
  await context.addInitScript({content: `window.GM_getResourceText = ${read};\n` +
    (before ? `(${before})();\n` : "") + `addEventListener("DOMContentLoaded", () => {\n${SCRIPT}\n});`});
  const p = await context.newPage();
  p.logs = [];
  p.on("console", (m) => p.logs.push(m.text()));
  p.records = records;
  p.stray = stray;
  p.done = () => context.close();
  await p.goto(url);
  await p.waitForTimeout(ms);
  return p;
}

const said = (p) => p.evaluate(() => ({
  why: document.documentElement.dataset.nhSignin || "",
  note: (document.getElementById("nh-signin-note") || {}).textContent || "",
  marks: Object.keys(sessionStorage).filter((k) => k.startsWith("nh-celigo-")).sort(),
  path: location.pathname,
}));

// Nothing the script says holds the email, the password or any part of them.
function safe(p, s) {
  for (const line of p.logs.filter((l) => l.startsWith("nh signin")).concat([s.why, s.note])) {
    for (const secret of [EMAIL, PASSWORD, "q7", "@", "Pa55"]) {
      assert.ok(!line.includes(secret), `nothing secret in: ${line}`);
    }
  }
  assert.deepStrictEqual(p.stray, [], "no other request");
}

async function check(p, want) {
  const s = await said(p);
  safe(p, s);
  if (want.why !== undefined) {
    assert.strictEqual(s.why, want.why, `said: ${s.why}`);
    assert.strictEqual(s.note, want.why ? `nh sign-in: ${want.why}` : "", "the note says the same");
  }
  if (want.steps !== undefined) {
    assert.deepStrictEqual(p.records.map((r) => r.step), want.steps, "each step submitted once");
  }
  return s;
}

const filledRight = (p) => {
  const [e, w] = p.records;
  assert.ok(e.email === EMAIL && e.password === "", "the email step got the email, typed, and nothing else");
  if (w) {
    assert.ok(w.password === PASSWORD, "the password step got the password, typed");
  }
};

async function test(name, fn) {
  try {
    await fn();
    results.push(`ok    ${name}`);
  } catch (e) {
    failures++;
    results.push(`FAIL  ${name}\n      ${String(e.message).split("\n")[0]}`);
  }
}

(async () => {
  const exe = process.env.CHROMIUM;
  browser = await chromium.launch(exe ? {executablePath: exe} : {});

  await test("same page: fills the email, Continue once, then the password, Sign in once", async () => {
    const p = await open(`${HOME}/signin`);
    await check(p, {why: "filled the password, clicked Sign in", steps: ["email", "password"]});
    filledRight(p);
    await p.done();
  });

  await test("signed in: the address moves to /home and the tab's step marks are cleared", async () => {
    const p = await open(`${HOME}/signin`, {ms: 4000});
    const s = await check(p, {steps: ["email", "password"]});
    assert.strictEqual(s.path, "/home");
    assert.deepStrictEqual(s.marks, ["nh-celigo-signins"], "only the sign-in count stays");
    await p.done();
  });

  await test("separate page load: the password step on its own page is filled and clicked once", async () => {
    const p = await open(`${HOME}/signin`, {html: app({mode: "separate", emailOnPassword: false}), ms: 4000});
    await check(p, {why: "filled the password, clicked Sign in", steps: ["email", "password"]});
    filledRight(p);
    assert.deepStrictEqual(p.records.map((r) => r.path), ["/signin", "/signin/password"]);
    await p.done();
  });

  await test("buttons disabled until typed: it fills, waits, clicks each once", async () => {
    const p = await open(`${HOME}/signin`, {html: app({disabled: true})});
    await check(p, {why: "filled the password, clicked Sign in", steps: ["email", "password"]});
    filledRight(p);
    await p.done();
  });

  await test("secrets file not filled in: does nothing and says so", async () => {
    const p = await open(`${HOME}/signin`, {secrets: "CELIGO_EMAIL=\nCELIGO_PASSWORD=\n"});
    await check(p, {why: "secrets file not filled in, sign in yourself", steps: []});
    assert.strictEqual(await p.inputValue("#metaEmail"), "");
    await p.done();
  });

  await test("secrets file missing: does nothing and says so", async () => {
    for (const secrets of ["MISSING", null, ""]) {
      const p = await open(`${HOME}/signin`, {secrets});
      await check(p, {why: "secrets file not found, run nh login install celigo", steps: []});
      await p.done();
    }
  });

  await test("an error on the page: nothing filled or clicked", async () => {
    const p = await open(`${HOME}/signin`, {html: app({error: "Your account is locked"})});
    await check(p, {why: "error message on the page, sign in yourself", steps: []});
    assert.strictEqual(await p.inputValue("#metaEmail"), "");
    await p.done();
  });

  // integrator.io's email step as read live: a required-field "*" in a span with an error colour class, and an input
  // whose class string holds Tailwind error variants. Neither is an error message.
  const LIVE_EMAIL = '<label class="text-sm flex items-center gap-x-2xs font-medium" for="metaEmail">Email ' +
    '<span class="text-semantic-error">*</span></label><input id="metaEmail" type="email" autocomplete="username" ' +
    'data-test="email" class="ring-offset-background placeholder:text-default-disabled peer flex w-full bg-surface ' +
    'aria-invalid:border-semantic-error aria-invalid:ring-semantic-error focus-visible:ring-error error:border-error ' +
    'data-[error=true]:text-semantic-error">';
  const live = (o) => app(o).replace(
    '<label for="metaEmail">Email *</label><input id="metaEmail" type="email" autocomplete="username">', LIVE_EMAIL);

  await test("live markup: a red required-field * and error-styled input classes are not an error, so it signs in",
    async () => {
      const html = live();
      assert.ok(html.includes("text-semantic-error"), "the live markup is in the page");
      const p = await open(`${HOME}/signin`, {html});
      await check(p, {why: "filled the password, clicked Sign in", steps: ["email", "password"]});
      filledRight(p);
      await p.done();
    });

  await test("live markup with a real message (an error class with words): stops", async () => {
    const html = live().replace('<div id="root"></div>',
      '<div id="root"></div><div class="error">Email not found</div>');
    const p = await open(`${HOME}/signin`, {html});
    await check(p, {why: "error message on the page, sign in yourself", steps: []});
    await p.done();
  });

  await test("an alert holding only a * is not an error", async () => {
    const p = await open(`${HOME}/signin`, {html: app({error: "*"})});
    await check(p, {why: "filled the password, clicked Sign in", steps: ["email", "password"]});
    await p.done();
  });

  await test("wrong password: one try, and a reload of the same tab tries nothing again", async () => {
    const p = await open(`${HOME}/signin`, {html: app({after: "error"})});
    await check(p, {why: "filled the password, clicked Sign in", steps: ["email", "password"]});
    await p.reload();
    await p.waitForTimeout(2500);
    await check(p, {why: "already tried the email in this tab, sign in yourself", steps: ["email", "password"]});
    await p.done();
  });

  await test("wrong password on a separate page: reloading it tries nothing again", async () => {
    const p = await open(`${HOME}/signin`, {html: app({mode: "separate", after: "error"}), ms: 4000});
    await check(p, {steps: ["email", "password"]});
    await p.reload();
    await p.waitForTimeout(2500);
    await check(p, {why: "already tried the password in this tab, sign in yourself", steps: ["email", "password"]});
    await p.done();
  });

  await test("two-factor asked: says so and fills nothing there", async () => {
    const p = await open(`${HOME}/signin`, {html: app({after: "mfa"}), ms: 4000});
    const s = await check(p, {why: "two-factor code asked, enter it yourself", steps: ["email", "password"]});
    assert.strictEqual(s.path, "/mfa/verify");
    assert.strictEqual(await p.inputValue("#code"), "");
    assert.deepStrictEqual(s.marks, ["nh-celigo-email", "nh-celigo-password", "nh-celigo-signins"],
      "the two-factor page clears nothing");
    await p.done();
  });

  await test("already signed in: a signed-in page clears old marks and does nothing else", async () => {
    const before = () => { sessionStorage.setItem("nh-celigo-email", String(Date.now()));
      sessionStorage.setItem("nh-celigo-password", String(Date.now())); };
    const p = await open(`${HOME}/home`, {before});
    const s = await check(p, {why: "", steps: []});
    assert.deepStrictEqual(s.marks, []);
    await p.done();
  });

  await test("signed out inside the app: moving to /signin without a page load still signs in", async () => {
    const p = await open(`${HOME}/home`, {ms: 500});
    await p.evaluate(() => window.go_to("/signin"));
    await p.waitForTimeout(3000);
    await check(p, {why: "filled the password, clicked Sign in", steps: ["email", "password"]});
    await p.done();
  });

  await test("3 sign-ins in 10 minutes in this tab: a 4th is refused", async () => {
    const before = () => { const t = Date.now(); sessionStorage.setItem("nh-celigo-signins", [t, t, t].join(",")); };
    const p = await open(`${HOME}/signin`, {before});
    await check(p, {why: "signed in 3 times in 10 minutes in this tab, sign in yourself", steps: []});
    await p.done();
  });

  await test("a Sign in with Google button inside the form is never clicked", async () => {
    const html = app().replace(`'<button id="go"`,
      `'<button type="button" onclick="window.__record({step: \\'google\\'})">Sign in with Google</button><button id="go"`);
    const p = await open(`${HOME}/signin`, {html});
    await check(p, {why: "filled the password, clicked Sign in", steps: ["email", "password"]});
    await p.done();
  });

  await test("two email fields on the page: unclear, so nothing is filled", async () => {
    const html = app().replace('<div id="root"></div>', '<div id="root"></div><input type="email" id="other">');
    const p = await open(`${HOME}/signin`, {html, ms: 21500});
    await check(p, {why: "no sign-in fields found, sign in yourself", steps: []});
    await p.done();
  });

  for (const [url, want] of [
    ["https://eu.integrator.io/signin", 2], ["http://integrator.io/signin", 0],
    ["https://integrator.io.evil.test/signin", 0], ["https://evilintegrator.io/signin", 0],
    ["https://x.integrator.io/signin", 0], ["https://integrator.io/signup", 0],
  ]) {
    await test(`as installed: ${url} ${want ? "signs in" : "does nothing"}`, async () => {
      const p = await open(url);
      await check(p, {steps: want ? ["email", "password"] : []});
      if (!want) {
        assert.strictEqual((await said(p)).why, "");
      }
      await p.done();
    });
  }

  await browser.close();
  console.log(results.join("\n"));
  console.log(`\n${results.length - failures} passed, ${failures} failed`);
  process.exit(failures ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
