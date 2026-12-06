// ==UserScript==
// @name         nh: integrator.io sign-in
// @namespace    nearly-headless
// @version      1.0.1
// @description  Signs in to integrator.io from a local secrets file: fills the email and clicks Continue once, fills the password and clicks Sign in once, then stops. Generated on this laptop by `nh login install celigo`.
// @match        https://integrator.io/*
// @match        https://eu.integrator.io/*
// @resource     secrets __NH_SECRETS_FILE_URL__
// @grant        GM_getResourceText
// @run-at       document-idle
// @noframes
// ==/UserScript==

// A template in the kit; `nh login install celigo` writes the installed copy on this laptop with the secrets file's
// place filled in (above), outside every repo. It never updates itself: run that command again to regenerate it.
// The secrets file (plain KEY=value lines, CELIGO_EMAIL and CELIGO_PASSWORD) is read through Tampermonkey's
// @resource, on each page load, and held in memory only.
// Two steps on the sign-in page (/signin), each done at most once per tab and never retried, since repeated tries risk
// a lockout:
//   email     fill the email, click Continue (or Next, Sign in) once
//   password  fill the password, click Sign in once
// It stops, and leaves the page to you, on: an error on the page, a step already done in this tab, a secrets file
// missing or not filled in, the two-factor page (/mfa/verify), or no single field and button to use.
// integrator.io is a one-page app: it can move to /signin without loading a page (a signed-out session), so the
// script looks at the address every second while the tab is open and acts when it reaches /signin. On any signed-in
// page it clears the tab's marks, so a later sign-out starts fresh; at most 3 sign-ins per tab in 10 minutes, so a
// sign-in that keeps bouncing back can't loop.
// Each run says why it stopped, in fixed words: a small note in the page's corner for about 20 seconds, one console
// line and the page's data-nh-signin attribute. Never the email, the password or anything from the file. No network:
// no @connect, no fetch; sessionStorage holds only the times a step was done.
(function (win) {
  "use strict";

  var WAIT_MS = 20000;  // how long a sign-in page gets to show its fields
  var STEP_MS = 250;
  var WATCH_MS = 1000;  // how often the address is looked at
  var ONCE_MS = 120000;  // a step done in this tab within this long is never done again
  var MARK = "nh-celigo-";  // sessionStorage key prefix: holds only times
  var MAX_SIGNINS = 3;  // sign-ins per tab ...
  var SIGNINS_MS = 600000;  // ... within this long; never cleared by a signed-in page
  var NOTE_MS = 20000;
  var HOSTS = ["integrator.io", "eu.integrator.io"];
  var EMAIL_KEY = "CELIGO_EMAIL";
  var PASSWORD_KEY = "CELIGO_PASSWORD";
  var WAITING = "waiting";

  // Runs only on https pages of the hosts above, by exact name. Never "contains" or a suffix.
  function allowed(protocol, hostname) {
    return protocol === "https:" && HOSTS.indexOf(String(hostname || "")) >= 0;
  }

  function onSignIn(path) {
    return path === "/signin" || path.indexOf("/signin/") === 0;
  }

  function onTwoFactor(path) {
    return path.indexOf("/mfa/") === 0;
  }

  // Pages someone reaches signed out: never a reason to clear the marks.
  function signedOut(path) {
    return onSignIn(path) || onTwoFactor(path) || /^\/(signup|request-reset|reset-password|set-initial-password|verify|change-email|accept-invite)(\/|$)/.test(path);
  }

  // The secrets file's two values, or why not. Plain KEY=value lines; # starts a comment. Held in memory only.
  function secrets(read) {
    var text;
    try {
      text = read();
    } catch (e) {
      text = null;
    }
    if (typeof text !== "string" || !text) {
      return {why: "secrets file not found, run nh login install celigo"};
    }
    var found = {};
    text.split(/\r?\n/).forEach(function (line) {
      var at = line.indexOf("=");
      if (at > 0 && line.trim().charAt(0) !== "#") {
        found[line.slice(0, at).trim()] = line.slice(at + 1).trim();
      }
    });
    var email = found[EMAIL_KEY] || "";
    var password = found[PASSWORD_KEY] || "";
    if (!email || !password || email.charAt(0) === "<" || password.charAt(0) === "<") {
      return {why: "secrets file not filled in, sign in yourself"};
    }
    return {email: email, password: password};
  }

  function shown(el) {
    return !!(el && el.getClientRects().length && win.getComputedStyle(el).visibility !== "hidden");
  }

  function usable(el) {
    return shown(el) && !el.disabled && !el.readOnly;
  }

  function all(scope, selector, test) {
    return Array.prototype.slice.call(scope.querySelectorAll(selector)).filter(test || shown);
  }

  // An error the page shows (a wrong password, a lock, an unknown email): a visible message with words in it (not a
  // required-field "*"), never a field, button or a wrapper holding them; or error words in the form's own text.
  // A message is an alert (role="alert", aria-live="assertive"), an id naming an error, or a whole class name that is
  // one ("error", "error-message"): a colour class ("text-semantic-error") or a styling variant
  // ("aria-invalid:border-error") is not.
  var ERROR_TEXT = /\b(invalid|incorrect|locked|too many|try again|not valid|failed|disabled|suspended)\b/i;
  var ERROR_ID = /(^|[-_\s])(error|errors|errormsg|error-?message|alert-danger)([-_\s]|$)/i;
  var ERROR_CLASS = /^(error|errors|errormsg|error-?message|alert-danger|alert-error)$/i;
  function errorShown(doc, near) {
    var boxes = all(doc, '[role="alert"], [aria-live="assertive"], [class*="error" i], [id*="error" i]')
      .filter(function (b) {
        if (/^(INPUT|BUTTON|SELECT|TEXTAREA|OPTION|LABEL)$/.test(b.tagName) ||
          b.querySelector("input, button, select, textarea")) {
          return false;
        }
        var named = b.getAttribute("role") === "alert" || b.getAttribute("aria-live") === "assertive" ||
          ERROR_ID.test(b.id || "") || String(b.getAttribute("class") || "").split(/\s+/).some(function (c) {
            return ERROR_CLASS.test(c);
          });
        return named && /[a-z]{2,}/i.test(b.textContent || "");
      });
    if (boxes.length) {
      return "error message on the page";
    }
    var form = near && (near.form || near.parentElement);
    return form && ERROR_TEXT.test(form.innerText || "") ? "error words in the form" : "";
  }

  // A button by what a person reads on it, tested whole: "Sign in" yes, "Sign in with Google" no.
  var GO = /^\s*(continue|next|sign ?in|log ?in)\s*$/i;
  function says(b) {
    var isButton = b.tagName === "INPUT" && /^(submit|button)$/i.test(b.type);
    return [b.innerText || b.textContent, b.getAttribute("aria-label"), isButton ? b.value : ""]
      .some(function (s) { return !!s && GO.test(String(s).replace(/\s+/g, " ")); });
  }

  function button(scope) {
    var found = all(scope, 'button, input[type="submit"], input[type="button"], [role="button"]').filter(says);
    return found.length === 1 ? found[0] : null;
  }

  // The step on screen: the password step when one password field shows, else the email step when one email field
  // shows; each with the one button in its form.
  function fields(doc) {
    var passwords = all(doc, 'input[type="password"]');
    if (passwords.length > 1) {
      return null;
    }
    var near = passwords[0];
    var emails = all(near && near.form || doc, 'input[type="email"], input[autocomplete="username"]');
    var email = emails.length === 1 ? emails[0] : null;
    if (!near && !email) {
      return null;
    }
    var go = button((near || email).form || doc);
    return go ? {step: near ? "password" : "email", email: email, password: near || null, go: go} : null;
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

  function forget() {
    try {
      ["email", "password"].forEach(function (step) { win.sessionStorage.removeItem(MARK + step); });
    } catch (e) {
      // nothing kept, nothing to clear
    }
  }

  // At most MAX_SIGNINS sign-ins per tab within SIGNINS_MS: their times, kept apart from the step marks.
  function anotherSignIn() {
    try {
      var now = Date.now();
      var times = String(win.sessionStorage.getItem(MARK + "signins") || "").split(",").map(Number)
        .filter(function (t) { return t > 0 && now - t < SIGNINS_MS; });
      if (times.length >= MAX_SIGNINS) {
        return false;
      }
      win.sessionStorage.setItem(MARK + "signins", times.concat([now]).join(","));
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

  // One step: fill once, then click once the button can be used. Returns why it stopped, or WAITING while the button
  // is disabled.
  function act(doc, f, s) {
    if (!f.filled) {
      var error = errorShown(doc, f.password || f.email);
      if (error) {
        return error + ", sign in yourself";
      }
      if (doneRecently(f.step)) {
        return "already tried the " + f.step + " in this tab, sign in yourself";
      }
      if (f.step === "email" && !anotherSignIn()) {
        return "signed in " + MAX_SIGNINS + " times in 10 minutes in this tab, sign in yourself";
      }
      if (!markDone(f.step)) {
        return "no tab storage, sign in yourself";
      }
      if (f.email && usable(f.email) && (f.step === "email" || !f.email.value)) {
        setValue(f.email, s.email);
      }
      if (f.password) {
        setValue(f.password, s.password);
      }
      f.filled = true;
    }
    if (f.go.disabled) {
      return WAITING;
    }
    f.go.click();
    return f.step === "email" ? "filled the email, clicked " + label(f.go) : "filled the password, clicked " + label(f.go);
  }

  function label(b) {  // the button's own fixed words, from a short list
    var m = GO.exec(String(b.innerText || b.textContent || b.value || b.getAttribute("aria-label") || ""));
    return m ? m[1].replace(/^\w/, function (c) { return c.toUpperCase(); }) : "the button";
  }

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

  function report(doc, why) {  // fixed words and small counts only: never the email, the password or the file
    try {
      doc.documentElement.dataset.nhSignin = why;
      win.console.info("nh signin: " + why);
      note(doc, why);
    } catch (e) {
      // nothing more to do
    }
    return why;
  }

  // On the sign-in page: do each step on screen once, watching for up to WAIT_MS after the last one; then stop.
  function signIn(doc, read) {
    var s = secrets(read);
    if (!s.email) {
      return Promise.resolve(s.why);
    }
    var until = Date.now() + WAIT_MS;
    var last = "no sign-in fields found, sign in yourself";
    var done = {};
    var filled = "";  // the step filled and waiting for its button
    return new Promise(function (resolve) {
      (function look() {
        if (!onSignIn(win.location.pathname)) {
          return resolve(last);
        }
        var f = fields(doc);
        if (f && !done[f.step]) {
          f.filled = filled === f.step;  // found again: the page may have redrawn it
          var why = act(doc, f, s);
          if (why === WAITING) {
            filled = f.step;
            last = "the " + label(f.go) + " button stays disabled, sign in yourself";
          } else {
            done[f.step] = true;
            filled = "";
            last = why;
            if (f.step === "password" || !/^filled/.test(why)) {
              return resolve(why);
            }
            until = Date.now() + WAIT_MS;  // the password step comes next, on this page or the next load
          }
        } else if (done.email && errorShown(doc, f && (f.password || f.email))) {
          return resolve("error message on the page after the email, sign in yourself");
        }
        if (Date.now() >= until) {
          return resolve(last);
        }
        win.setTimeout(look, STEP_MS);
      })();
    });
  }

  // Watch the address while the tab is open: act on reaching the sign-in page, say so on the two-factor page, clear
  // the marks on a signed-in page.
  function start(guard, read) {
    var loc = win.location;
    var doc = win.document;
    if (!(guard || allowed)(loc.protocol, loc.hostname)) {
      return Promise.resolve("not here");
    }
    read = read || function () { return GM_getResourceText("secrets"); };
    var seen = "";
    var busy = false;
    var first = null;
    function tick() {
      var path = loc.pathname;
      var where = onSignIn(path) ? "/signin" : path;  // the sign-in pages count as one arrival
      if (busy || where === seen) {
        return first;
      }
      seen = where;
      var run;
      if (onSignIn(path)) {
        busy = true;
        run = signIn(doc, read).then(function (why) {
          busy = false;  // an address that moved meanwhile is looked at on the next tick
          return report(doc, why);
        });
      } else if (onTwoFactor(path)) {
        run = Promise.resolve(report(doc, "two-factor code asked, enter it yourself"));
      } else {
        if (!signedOut(path)) {
          forget();
        }
        run = Promise.resolve("not here");
      }
      first = first || run;
      return run;
    }
    var ran = tick();
    win.setInterval(tick, WATCH_MS);
    return ran;
  }

  if (win.__nhSigninTest) {  // the kit's tests drive it with their own host guard and secrets
    win.__nhSignin = {allowed: allowed, start: start, secrets: secrets};
    return;
  }
  start();
})(window);
