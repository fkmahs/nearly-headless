// ==UserScript==
// @name         nh: NetSuite sign-in
// @namespace    nearly-headless
// @version      1.3.1
// @description  After the password manager fills NetSuite's sign-in page (reloading an unfilled one up to 3 times): clicks Log In once, then on the two-factor page pastes a 6-digit code from the clipboard, ticks "trust this device" and submits once. Then stops.
// @match        https://netsuite.com/*
// @match        https://*.netsuite.com/*
// @grant        none
// @run-at       document-idle
// @noframes
// @updateURL    https://raw.githubusercontent.com/fkmahs/nearly-headless/main/toolkits/netsuite/signin.user.js
// @downloadURL  https://raw.githubusercontent.com/fkmahs/nearly-headless/main/toolkits/netsuite/signin.user.js
// ==/UserScript==

// Two halves, one per page, each acting at most once and then stopping (no retries: repeated tries risk a lockout).
// Anything unexpected (a clipboard that isn't exactly 6 digits, an error on the page, the same step done in this tab
// in the last 2 minutes) means: do nothing, leave the page to you. The one exception: a login page whose fields are
// still empty after 10 seconds in a visible tab is reloaded, at most 3 times per tab within 5 minutes.
// A reload submits nothing; never after an error, after Log In was clicked, or on 2FA pages.
//   login     on the login page, once the email and password fields are both filled, click Log In once
//   fill-2fa  on the two-factor page, read the clipboard; if it is exactly 6 digits, put it in the code field, tick
//             "trust this device" if it is there, submit once
// It never reads the password beyond checking the field isn't empty, never keeps, logs, sends or shows the password
// or the code, reads the clipboard only on the two-factor page, and makes no network calls.
// Each run says why it stopped, in plain words: in a small note in the page's corner for about 20 seconds ("nh sign-in:
// code not in clipboard, paste it yourself"), in one console line and in the page's data-nh-signin attribute. Fixed
// words and small counts only, never a value, the clipboard or the code.
// On a signed-in NetSuite page (any page outside the sign-in pages) it clears its marks for the tab, so a sign-out
// after a sign-in starts fresh; a failed sign-in never reaches such a page, so the marks still stop a loop.
(function (win) {
  "use strict";

  var WAIT_MS = 10000;  // how long the password manager gets to fill the fields
  var STEP_MS = 250;
  var HIDDEN_STEP_MS = 1000;
  var ONCE_MS = 120000;  // a step done in this tab within this long is never done again (a failed sign-in reloads)
  var MARK = "nh-signin-";  // sessionStorage key prefix: holds only the time a step was done, or a reload count
  var MAX_RELOADS = 3;  // an unfilled login page is reloaded at most this often per tab ...
  var RELOAD_MS = 300000;  // ... within this long of the first reload
  var EMPTY = "waiting for the password manager";
  var DISABLED = "Log In button stays disabled, sign in yourself";
  var NOTE_MS = 20000;  // how long the note stays in the corner
  var RELOAD_DELAY_MS = 2000;  // so the note can be read before a reload

  // Runs only on https pages of netsuite.com or a host ending in .netsuite.com. Never "contains".
  function allowed(protocol, hostname) {
    var h = String(hostname || "").toLowerCase();
    return protocol === "https:" && /^[a-z0-9.-]+$/.test(h) && (h === "netsuite.com" || h.endsWith(".netsuite.com"));
  }

  function shown(el) {
    return !!(el && el.getClientRects().length && win.getComputedStyle(el).visibility !== "hidden");
  }

  function visible(el) {  // shown and usable
    return shown(el) && !el.disabled;
  }

  function all(scope, selector, test) {
    return Array.prototype.slice.call(scope.querySelectorAll(selector)).filter(test || visible);
  }

  function words(el) {  // what a person reads for a field or button: its label, name, placeholder, text
    var isButton = el.tagName === "INPUT" && /^(submit|button)$/i.test(el.type);  // never a typed field's value
    var parts = [el.id, el.name, el.placeholder, isButton ? el.value : "", el.getAttribute("aria-label"),
      el.textContent];
    var labels = el.labels ? Array.prototype.slice.call(el.labels) : [];
    labels.forEach(function (l) { parts.push(l.textContent); });
    return parts.filter(Boolean).join(" ").replace(/\s+/g, " ").trim();
  }

  // An error NetSuite shows (a wrong password, a wrong or expired code, a lock): the step is not done again. It counts
  // only when it can be seen and says something: a visible alert or error message with text of its own (not a
  // wrapper holding fields or buttons, not an empty slot), or error words in the form's own text.
  var ERROR_TEXT = /\b(invalid|incorrect|locked|too many|try again|not valid|failed)\b/i;
  var ERROR_BOX = /(^|[-_\s])(error|errors|errormsg|error-?message|alert-danger)([-_\s]|$)/i;
  function errorShown(doc, near) {
    var boxes = all(doc, '[role="alert"], [aria-live="assertive"], [class*="error" i], [id*="error" i]')
      .filter(function (b) {
        var named = b.getAttribute("role") === "alert" || b.getAttribute("aria-live") === "assertive" ||
          ERROR_BOX.test(b.getAttribute("class") || "") || ERROR_BOX.test(b.id || "");
        return named && !b.querySelector("input, button, select, textarea") && b.textContent.trim().length > 0;
      });
    if (boxes.length) {
      return "error message on the page";
    }
    var form = near && (near.form || near.parentElement);
    return form && ERROR_TEXT.test(form.innerText || "") ? "error words in the form" : "";
  }

  function onSignInPath(loc) {  // NetSuite's sign-in pages sit under a path with "login" in it
    return /login/i.test(loc.pathname);
  }

  function onChallengePath(loc) {  // the two-factor page: /app/login/secure/loginchallenge/entry.nl
    return /\/loginchallenge\//i.test(loc.pathname);
  }

  // A button by what a person reads on it: its visible text, else its aria-label, else an input button's value, each
  // tested alone (never with its id or name joined in: "uif74 Submit" is not "Submit").
  function says(b, pattern) {
    var isButton = b.tagName === "INPUT" && /^(submit|button)$/i.test(b.type);
    return [b.innerText || b.textContent, b.getAttribute("aria-label"), isButton ? b.value : ""]
      .some(function (s) { return !!s && pattern.test(String(s).replace(/\s+/g, " ")); });
  }

  function button(scope, pattern, test) {
    var found = all(scope, 'button, input[type="submit"], input[type="button"], [role="button"]', test)
      .filter(function (b) { return says(b, pattern); });
    return found.length === 1 ? found[0] : null;
  }

  // The login page's fields and Log In button, found while shown even if disabled (a Log In button may stay disabled
  // until both fields are filled).
  function loginFields(doc) {
    var passwords = all(doc, 'input[type="password"]', shown);
    if (passwords.length !== 1) {
      return null;
    }
    var form = passwords[0].form || doc;
    var emails = all(form, 'input[type="email"], input[name="email"], input[id="email"], input[autocomplete="username"]',
      shown);
    var go = doc.getElementById("login-submit");
    go = shown(go) ? go : button(form, /^\s*(log ?in|sign ?in)\s*$/i, shown);
    return emails.length === 1 && go ? {email: emails[0], password: passwords[0], go: go} : null;
  }

  var CODE_FIELD = /code|otp|token|verif|totp|authenticat|one.time|passcode/i;
  var TWO_FACTOR_PAGE = /verification code|authenticat|two.factor|2fa|one.time|security code|6.digit/i;
  var GO_2FA = /^\s*(submit|verify|continue|next|log ?in|sign ?in|confirm)\s*$/i;
  // The two-factor page's code field, submit button and trust box; {why} when it isn't one, or isn't clear enough.
  function codeFields(doc, challenge) {
    var text = doc.body ? doc.body.innerText || "" : "";
    if (!challenge && (all(doc, 'input[type="password"]').length || !TWO_FACTOR_PAGE.test(text))) {
      return {why: "not a two-factor page"};
    }
    var types = 'input[type="text"], input[type="tel"], input[type="number"], input:not([type])' +
      (challenge ? ', input[type="password"]' : "");  // a code field may hide what is typed
    var inputs = all(doc, types);
    var named = inputs.filter(function (i) {
      return i.getAttribute("autocomplete") === "one-time-code" || CODE_FIELD.test(words(i)) ||
        (challenge && (i.getAttribute("inputmode") === "numeric" || i.maxLength === 6));
    });
    var code = named.length === 1 ? named[0] : named.length === 0 && inputs.length === 1 ? inputs[0] : null;
    if (!code) {
      return {why: "no code field (" + Math.min(inputs.length, 9) + " inputs, " + Math.min(named.length, 9) +
        " code-like)"};
    }
    var scope = code.form || doc;
    var go = button(scope, GO_2FA);
    if (!go && code.form) {  // else the form's one submit button, whatever it says
      var submits = all(code.form, 'button[type="submit"], input[type="submit"], button:not([type])');
      go = submits.length === 1 ? submits[0] : null;
    }
    if (!go) {
      return {why: "no single submit button"};
    }
    var trust = Array.prototype.slice.call(doc.querySelectorAll('input[type="checkbox"]')).filter(function (c) {
      return /trust/i.test(words(c) + " " + (c.parentElement ? c.parentElement.textContent : ""));
    });
    return {code: code, go: go, trust: trust.length === 1 ? trust[0] : null};
  }

  function doneRecently(step) {
    try {
      var at = Number(win.sessionStorage.getItem(MARK + step) || 0);
      return at > 0 && Date.now() - at < ONCE_MS;
    } catch (e) {
      return true;  // can't tell: do nothing
    }
  }

  function markDone(step) {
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

  // Only visible time counts. In the background, an optional login check can still finish the step.
  function watchVisible(doc, remaining, check, hiddenLogin) {
    var until = Date.now() + remaining, timer;
    function stop() {
      win.clearTimeout(timer);
      doc.removeEventListener("visibilitychange", changed);
    }
    function tick(resumed) {
      // Check on return too: a throttled background timer may have missed the last fill.
      if ((doc.hidden || resumed) && hiddenLogin && hiddenLogin()) {
        return stop();
      }
      if (doc.hidden) {
        if (hiddenLogin) {
          timer = win.setTimeout(tick, HIDDEN_STEP_MS);
        }
        return;
      }
      var left = Math.max(0, until - Date.now());
      var delay = check(left);
      if (delay && left) {
        timer = win.setTimeout(tick, Math.min(delay, left));
      } else {
        stop();
      }
    }
    function changed() {
      win.clearTimeout(timer);
      if (doc.hidden) {
        remaining = Math.max(0, until - Date.now());
      } else {
        until = Date.now() + remaining;
      }
      tick(!doc.hidden);
    }
    doc.addEventListener("visibilitychange", changed);
    tick();
    return stop;
  }

  function visibleTimeout(doc, ms, action, hiddenLogin) {
    return watchVisible(doc, ms, function (left) {
      if (left) {
        return left;
      }
      action();
    }, hiddenLogin);
  }

  function focused(doc) {  // the clipboard can be read only while the page has focus; wait for it, once
    if (doc.hasFocus()) {
      return Promise.resolve(true);
    }
    return new Promise(function (resolve) {
      function focus() {
        if (doc.hidden) {
          return;
        }
        win.removeEventListener("focus", focus);
        stop();
        resolve(true);
      }
      var stop = visibleTimeout(doc, WAIT_MS, function () {
        win.removeEventListener("focus", focus);
        resolve(false);
      });
      win.addEventListener("focus", focus);
    });
  }

  // login: click Log In once, when both fields are filled and the button can be used. Returns why it stopped, or
  // EMPTY or DISABLED while it may still wait.
  function login(doc, f) {
    var error = errorShown(doc, f.password);
    if (error) {
      return error + ", sign in yourself";
    }
    if (doneRecently("login")) {
      return "already tried in this tab, sign in yourself";
    }
    if (!(f.email.value.length > 0 && f.password.value.length > 0)) {
      return EMPTY;
    }
    if (f.go.disabled) {
      return DISABLED;
    }
    if (!markDone("login")) {
      return "no tab storage, sign in yourself";
    }
    f.go.click();
    return "clicked Log In";
  }

  // fill-2fa: one clipboard read; exactly 6 digits, or nothing.
  function fill2fa(doc, f) {
    var error = errorShown(doc, f.code);
    if (error) {
      return Promise.resolve(error + ", enter the code yourself");
    }
    if (doneRecently("2fa")) {
      return Promise.resolve("already tried the code in this tab, enter it yourself");
    }
    if (!markDone("2fa")) {
      return Promise.resolve("no tab storage, enter the code yourself");
    }
    return focused(doc).then(function (ok) {
      if (!ok) {
        return "page never had focus, paste the code yourself";
      }
      return win.navigator.clipboard.readText().then(function (clip) {
        if (!/^\d{6}$/.test(clip)) {
          return "code not in clipboard, paste it yourself";
        }
        setValue(f.code, clip);
        if (f.trust && !f.trust.checked) {  // a styled checkbox hides the box itself: then its label takes the click
          var label = visible(f.trust) ? f.trust : (f.trust.labels || [])[0];
          if (label) {
            label.click();
          }
        }
        f.go.click();
        return "submitted the code" + (f.trust ? ", trusted this device" : "");
      }, function () {
        return "clipboard not allowed, paste the code yourself";
      });
    });
  }

  // An unfilled login page, at the end of its wait: reload it, the reloads counted in this tab (a count and a time).
  function reloadOrStop() {
    try {
      var kept = String(win.sessionStorage.getItem(MARK + "reloads") || "").split(":");
      var count = Number(kept[0]) || 0;
      var first = Number(kept[1]) || 0;
      if (!(first > 0 && Date.now() - first < RELOAD_MS)) {
        count = 0;
        first = Date.now();
      }
      if (count >= MAX_RELOADS) {
        return {why: "password manager didn't fill the page after " + MAX_RELOADS + " reloads, sign in yourself"};
      }
      win.sessionStorage.setItem(MARK + "reloads", (count + 1) + ":" + first);
      return {why: EMPTY + " (reload " + (count + 1) + " of " + MAX_RELOADS + ")", reload: true};
    } catch (e) {
      return {why: "password manager didn't fill the page, sign in yourself"};
    }
  }

  // A sign-out after a sign-in starts fresh: on a signed-in page, this tab's marks and reload count are cleared.
  function forget() {
    try {
      ["login", "2fa", "reloads"].forEach(function (step) { win.sessionStorage.removeItem(MARK + step); });
    } catch (e) {
      // nothing kept, nothing to clear
    }
  }

  // A small note in the bottom right corner, away from the centred sign-in form; it goes after NOTE_MS or a click.
  function note(doc, why) {
    var old = doc.getElementById("nh-signin-note");
    if (old) {
      old.remove();
    }
    var box = doc.createElement("div");
    box.id = "nh-signin-note";
    box.textContent = "nh sign-in: " + why;
    box.title = "Click to close";
    var css = box.style;
    css.position = "fixed";
    css.right = "12px";
    css.bottom = "12px";
    css.zIndex = "2147483647";
    css.maxWidth = "320px";
    css.padding = "8px 12px";
    css.font = "13px/1.4 sans-serif";
    css.color = "#fff";
    css.background = "rgba(32, 32, 32, 0.9)";
    css.borderRadius = "6px";
    css.cursor = "pointer";
    box.addEventListener("click", function () { box.remove(); });
    (doc.body || doc.documentElement).appendChild(box);
    win.setTimeout(function () { box.remove(); }, NOTE_MS);
  }

  function report(doc, why) {  // fixed words and small counts only: never a value, the clipboard or the code
    try {
      doc.documentElement.dataset.nhSignin = why;
      win.console.info("nh signin: " + why);
      note(doc, why);
    } catch (e) {
      // nothing more to do
    }
    return why;
  }

  // Watch for up to 10 visible seconds; act on the first sign-in page found, at most once, then stop.
  function start(guard) {
    var loc = win.location;
    var doc = win.document;
    if (!(guard || allowed)(loc.protocol, loc.hostname)) {
      return Promise.resolve("not here");
    }
    if (!onSignInPath(loc)) {  // a signed-in NetSuite page: start fresh after a sign-out, and say nothing
      forget();
      return Promise.resolve("not here");
    }
    var challenge = onChallengePath(loc);
    var last = "no sign-in page";
    var reload = false;
    function checkLogin() {
      var f = challenge ? null : loginFields(doc);
      return f ? login(doc, f) : null;
    }
    // A background fill can arrive even during the reload notice. A click or error cancels that reload.
    function hiddenLogin(finish) {
      if (challenge) {
        return null;
      }
      return function () {
        var why = checkLogin();
        if (!why || why === EMPTY || why === DISABLED) {
          return false;
        }
        finish(why);
        return true;
      };
    }
    function say(why) {
      return report(doc, why);
    }
    return new Promise(function (resolve) {
      watchVisible(doc, WAIT_MS, function (left) {
        last = checkLogin();
        if (last) {
          if (last !== EMPTY && last !== DISABLED) {
            return resolve(last);
          }
        } else {
          var c = codeFields(doc, challenge);
          if (c.code) {
            return resolve(fill2fa(doc, c));
          }
          last = challenge || c.why !== "not a two-factor page" ? c.why + ", enter the code yourself" :
            "no login or code fields found, sign in yourself";
        }
        if (!left) {
          if (last === EMPTY) {  // only an unfilled login page, never the two-factor page
            var r = reloadOrStop();
            reload = !!r.reload;
            last = r.why;
          }
          return resolve(last);
        }
        return STEP_MS;
      }, hiddenLogin(resolve));
    }).then(function (why) {
      say(why);
      if (reload) {
        visibleTimeout(doc, RELOAD_DELAY_MS, function () { win.location.reload(); }, hiddenLogin(say));
      }
      return why;
    });
  }

  if (win.__nhSigninTest) {  // the kit's tests drive it with their own host guard
    win.__nhSignin = {allowed: allowed, start: start};
    return;
  }
  start();
})(window);
