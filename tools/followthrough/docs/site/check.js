/* Check one thread (ADR 0034). Nothing loads until the visitor presses the button: then Pyodide comes from
   jsDelivr, the repository's own Python files are written into its file system, and followthrough.check.run
   reads the thread from GitHub without a token. Every text comes from the page's config block (locales/). */
(function () {
  "use strict";
  var cfg = JSON.parse(document.getElementById("check-config").textContent);
  var s = cfg.strings;
  var form = document.getElementById("ask");
  var input = document.getElementById("ask-n");
  var button = form.querySelector("button");
  var status = document.getElementById("ask-status");
  var answer = document.getElementById("answer");
  var py = null;

  function fill(text, values) {
    return text.replace(/\{(\w+)\}/g, function (all, key) { return key in values ? String(values[key]) : all; });
  }

  function say(text, isError, withLink) {
    status.textContent = text;
    status.classList.toggle("is-error", Boolean(isError));
    if (withLink) {
      var a = document.createElement("a");
      a.href = cfg.frozen_url;
      a.textContent = s.frozen_link;
      status.appendChild(document.createTextNode(" "));
      status.appendChild(a);
    }
  }

  function loadScript(src) {
    return new Promise(function (resolve, reject) {
      var tag = document.createElement("script");
      tag.src = src;
      tag.onload = resolve;
      tag.onerror = reject;
      document.head.appendChild(tag);
    });
  }

  function start() {
    if (py) return py;
    py = loadScript(cfg.pyodide_url + "pyodide.js")
      .then(function () { return window.loadPyodide({ indexURL: cfg.pyodide_url }); })
      .then(function (pyodide) {
        return pyodide.loadPackage(cfg.packages).then(function () {
          return Promise.all(cfg.files.map(function (path) {
            return fetch(cfg.py_url + path).then(function (r) {
              if (!r.ok) throw new Error(path);
              return r.text();
            }).then(function (text) {
              var full = cfg.fs_root + "/" + path;
              pyodide.FS.mkdirTree(full.slice(0, full.lastIndexOf("/")));
              pyodide.FS.writeFile(full, text);
            });
          }));
        }).then(function () {
          pyodide.runPython("import sys; sys.path.insert(0, '" + cfg.fs_root + "/src')");
          return pyodide.pyimport("followthrough.check");
        });
      });
    py.catch(function () { py = null; });
    return py;
  }

  function nextFrame() {
    return new Promise(function (resolve) { requestAnimationFrame(function () { setTimeout(resolve, 0); }); });
  }

  function clock(epoch) {
    return new Date(Number(epoch) * 1000).toLocaleTimeString(document.documentElement.lang, { hour: "2-digit", minute: "2-digit" });
  }

  function show(out, number) {
    var rate = out.rate || {};
    var meta = [];
    if (out.requests) meta.push(fill(s.requests, { n: out.requests }));
    if (rate.remaining && rate.limit) {
      meta.push(fill(s.rate_left, { remaining: rate.remaining, limit: rate.limit, time: rate.reset ? clock(rate.reset) : "" }));
    }
    if (!out.ok) {
      var key = "err_" + (out.error || "http");
      answer.hidden = true;
      say(fill(s[key] || s.err_http, { number: number, repo: cfg.repo }) + (meta.length ? " " + meta.join(" ") : ""),
          true, out.error === "rate_limited");
      return;
    }
    var link = document.getElementById("a-num");
    link.href = fill(cfg.thread_url, { number: out.number, path: cfg.thread_paths[out.kind] || cfg.thread_paths.issue });
    link.textContent = "#" + out.number;
    var facts = document.getElementById("a-facts");
    facts.textContent = "";
    answer.className = "answer";
    if (!out.open) {
      document.getElementById("a-action").textContent = "";
      document.getElementById("a-line").textContent = fill(s.closed, { number: out.number });
    } else {
      answer.classList.add("tone-" + out.item.action);
      document.getElementById("a-action").textContent = out.action;
      document.getElementById("a-line").textContent = out.line;
      out.facts.forEach(function (text) {
        var chip = document.createElement("span");
        chip.textContent = text;
        facts.appendChild(chip);
      });
    }
    var when = out.as_of ? fill(s.as_of, { time: out.as_of }) + " " : "";
    document.getElementById("a-meta").textContent = when + meta.join(" ");
    answer.hidden = false;
    say("");
    answer.scrollIntoView({ block: "nearest" });
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var typed = input.value.trim().replace(/^#/, "");
    if (!/^[0-9]{1,9}$/.test(typed) || Number(typed) === 0) {
      say(s.err_invalid, true);
      input.focus();
      return;
    }
    button.disabled = true;
    button.textContent = s.busy;
    say(py ? fill(s.reading, { number: typed }) : s.loading);
    start()
      .then(function (check) {
        say(fill(s.reading, { number: typed }));
        return nextFrame().then(function () {
          var out = check.run(cfg.repo, typed, cfg.lang, function () { return new XMLHttpRequest(); });
          show(JSON.parse(out), typed);
        });
      }, function () {
        say(navigator.onLine === false ? s.err_offline : s.err_python, true, navigator.onLine !== false);
      })
      .catch(function () { say(s.err_http, true); })
      .then(function () {
        button.disabled = false;
        button.textContent = s.button;
      });
  });
})();
