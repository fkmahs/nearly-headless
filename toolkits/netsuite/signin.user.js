// ==UserScript==
// @name         nh: NetSuite sign-in
// @namespace    nearly-headless
// @version      1.0.0
// @description  After the password manager fills NetSuite's sign-in page: clicks Log In once, then on the two-factor page pastes a 6-digit code from the clipboard, ticks "trust this device" and submits once. Then stops.
// @match        https://netsuite.com/*
// @match        https://*.netsuite.com/*
// @grant        none
// @run-at       document-idle
// @noframes
// @updateURL    https://raw.githubusercontent.com/fkmahs/nearly-headless/main/toolkits/netsuite/signin.user.js
// @downloadURL  https://raw.githubusercontent.com/fkmahs/nearly-headless/main/toolkits/netsuite/signin.user.js
// ==/UserScript==

// Two halves, one per page, each acting at most once and then stopping (no loops, no retries: repeated tries risk a
// lockout). Anything unexpected (fields still empty after 10 seconds, a clipboard that isn't exactly 6 digits, an
// error on the page, the same step done in this tab in the last 2 minutes) means: do nothing, leave the page to you.
//   login     on the login page, once the email and password fields are both filled, click Log In once
//   fill-2fa  on the two-factor page, read the clipboard; if it is exactly 6 digits, put it in the code field, tick
//             "trust this device" if it is there, submit once
// It never reads the password beyond checking the field isn't empty, never keeps, logs, sends or shows the password
// or the code, reads the clipboard only on the two-factor page, and makes no network calls.
(function (win) {
  "use strict";

  var WAIT_MS = 10000;  // how long the password manager gets to fill the fields
  var STEP_MS = 250;
  var ONCE_MS = 120000;  // a step done in this tab within this long is never done again (a failed sign-in reloads)
  var MARK = "nh-signin-";  // sessionStorage key prefix: holds only the time a step was done

  // Runs only on https pages of netsuite.com or a host ending in .netsuite.com. Never "contains".
  function allowed(protocol, hostname) {
    var h = String(hostname || "").toLowerCase();
    return protocol === "https:" && /^[a-z0-9.-]+$/.test(h) && (h === "netsuite.com" || h.endsWith(".netsuite.com"));
  }

  function visible(el) {
    return !!(el && !el.disabled && el.getClientRects().length && win.getComputedStyle(el).visibility !== "hidden");
  }

  function all(doc, selector) {
    return Array.prototype.slice.call(doc.querySelectorAll(selector)).filter(visible);
  }

  function words(el) {  // what a person reads for a field or button: its label, name, placeholder, text
    var isButton = el.tagName === "INPUT" && /^(submit|button)$/i.test(el.type);  // never a typed field's value
    var parts = [el.id, el.name, el.placeholder, isButton ? el.value : "", el.getAttribute("aria-label"),
      el.textContent];
    var labels = el.labels ? Array.prototype.slice.call(el.labels) : [];
    labels.forEach(function (l) { parts.push(l.textContent); });
    return parts.filter(Boolean).join(" ").replace(/\s+/g, " ").trim();
  }

  // An error NetSuite shows (a wrong password, a wrong or expired code, a lock): the step is not done again.
  var ERROR_TEXT = /\b(invalid|incorrect|locked|too many|try again|not valid|failed)\b/i;
  function errorShown(doc) {
    var boxes = all(doc, '[role="alert"], .error, .errorMsg, [class*="error" i], [id*="error" i]');
    if (boxes.some(function (b) { return b.textContent.trim().length > 0; })) {
      return true;
    }
    return ERROR_TEXT.test(doc.body ? doc.body.innerText || "" : "");
  }

  function onSignInPath(loc) {  // NetSuite's sign-in pages sit under a path with "login" in it
    return /login/i.test(loc.pathname);
  }

  function button(scope, pattern) {
    var found = all(scope, 'button, input[type="submit"], input[type="button"], [role="button"]')
      .filter(function (b) { return pattern.test(words(b)); });
    return found.length === 1 ? found[0] : null;
  }

  function loginFields(doc) {
    var passwords = all(doc, 'input[type="password"]');
    if (passwords.length !== 1) {
      return null;
    }
    var form = passwords[0].form || doc;
    var emails = all(form, 'input[type="email"], input[name="email"], input[id="email"], input[autocomplete="username"]');
    var go = doc.getElementById("login-submit");
    go = visible(go) ? go : button(form, /^\s*(log ?in|sign ?in)\s*$/i);
    return emails.length === 1 && go ? {email: emails[0], password: passwords[0], go: go} : null;
  }

  var CODE_FIELD = /code|otp|token|verif|totp|authenticat|one.time/i;
  var TWO_FACTOR_PAGE = /verification code|authenticat|two.factor|2fa|one.time|security code/i;
  function codeFields(doc) {
    if (all(doc, 'input[type="password"]').length || !TWO_FACTOR_PAGE.test(doc.body ? doc.body.innerText || "" : "")) {
      return null;
    }
    var inputs = all(doc, 'input[type="text"], input[type="tel"], input[type="number"], input:not([type])');
    var named = inputs.filter(function (i) {
      return i.getAttribute("autocomplete") === "one-time-code" || CODE_FIELD.test(words(i));
    });
    var code = named.length === 1 ? named[0] : named.length === 0 && inputs.length === 1 ? inputs[0] : null;
    if (!code) {
      return null;
    }
    var scope = code.form || doc;
    var go = button(scope, /^\s*(submit|verify|continue|next|log ?in|sign ?in)\s*$/i);
    var trust = Array.prototype.slice.call(doc.querySelectorAll('input[type="checkbox"]')).filter(function (c) {
      return /trust/i.test(words(c) + " " + (c.parentElement ? c.parentElement.textContent : ""));
    });
    return go ? {code: code, go: go, trust: trust.length === 1 ? trust[0] : null} : null;
  }

  function doneRecently(win, step) {
    try {
      var at = Number(win.sessionStorage.getItem(MARK + step) || 0);
      return at > 0 && Date.now() - at < ONCE_MS;
    } catch (e) {
      return true;  // can't tell: do nothing
    }
  }

  function markDone(win, step) {
    try {
      win.sessionStorage.setItem(MARK + step, String(Date.now()));
      return true;
    } catch (e) {
      return false;
    }
  }

  function setValue(input, text) {  // as typing would, so the page's own scripts see it
    var setter = Object.getOwnPropertyDescriptor(win.HTMLInputElement.prototype, "value").set;
    setter.call(input, text);
    input.dispatchEvent(new win.Event("input", {bubbles: true}));
    input.dispatchEvent(new win.Event("change", {bubbles: true}));
  }

  function focused(doc) {  // the clipboard can be read only while the page has focus; wait for it, once
    if (doc.hasFocus()) {
      return Promise.resolve(true);
    }
    return new Promise(function (resolve) {
      var timer = win.setTimeout(function () { resolve(false); }, WAIT_MS);
      win.addEventListener("focus", function () { win.clearTimeout(timer); resolve(true); }, {once: true});
    });
  }

  // login: click Log In once, when both fields are filled. Returns what it did, for the tests.
  function login(doc, f) {
    if (errorShown(doc) || doneRecently(win, "login")) {
      return "left";
    }
    if (!(f.email.value.length > 0 && f.password.value.length > 0)) {
      return "waiting";
    }
    if (!markDone(win, "login")) {
      return "left";
    }
    f.go.click();
    return "clicked";
  }

  // fill-2fa: one clipboard read; exactly 6 digits, or nothing.
  function fill2fa(doc, f) {
    if (errorShown(doc) || doneRecently(win, "2fa") || !markDone(win, "2fa")) {
      return Promise.resolve("left");
    }
    return focused(doc).then(function (ok) {
      return ok ? win.navigator.clipboard.readText() : "";
    }).then(function (clip) {
      if (!/^\d{6}$/.test(clip)) {
        return "left";
      }
      setValue(f.code, clip);
      if (f.trust && !f.trust.checked) {  // a styled checkbox hides the box itself: then its label takes the click
        var label = visible(f.trust) ? f.trust : (f.trust.labels || [])[0];
        if (label) {
          label.click();
        }
      }
      f.go.click();
      return "submitted";
    }, function () {
      return "left";  // the clipboard was refused or unreadable
    });
  }

  // Watch the page for up to 10 seconds; act on the first sign-in page found, at most once, then stop.
  function start(guard) {
    var loc = win.location;
    if (!(guard || allowed)(loc.protocol, loc.hostname) || !onSignInPath(loc)) {
      return Promise.resolve("not here");
    }
    var doc = win.document;
    var until = Date.now() + WAIT_MS;
    return new Promise(function (resolve) {
      (function look() {
        var f = loginFields(doc);
        var said = f ? login(doc, f) : null;
        if (said && said !== "waiting") {
          return resolve(said);
        }
        var c = f ? null : codeFields(doc);
        if (c) {
          return fill2fa(doc, c).then(resolve);
        }
        if (Date.now() >= until) {
          return resolve(said === "waiting" ? "fields still empty" : "no sign-in page");
        }
        win.setTimeout(look, STEP_MS);
      })();
    });
  }

  if (win.__nhSigninTest) {  // the kit's tests drive it with their own host guard
    win.__nhSignin = {allowed: allowed, start: start};
    return;
  }
  start();
})(window);
