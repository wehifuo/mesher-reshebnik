(function () {
  "use strict";

  var INDEX_URL = "data/index.json";
  var TASKS_URL = "data/tasks.json";
  var LS_RECENT = "mesher_recent_v1";
  var index = null;
  var loadingIndex = null;
  var tasksMeta = null;
  var loadingTasks = null;
  var searchBuilt = false;
  var invIndex = null; // key -> {num: count}
  var docKeys = null; // num -> set of keys

  var NEED_KEYS = true;

  var STOPWORDS = {
    "и": 1, "в": 1, "во": 1, "на": 1, "с": 1, "со": 1, "по": 1, "не": 1, "что": 1,
    "как": 1, "для": 1, "от": 1, "до": 1, "из": 1, "к": 1, "ко": 1, "у": 1, "о": 1,
    "об": 1, "а": 1, "но": 1, "или": 1, "при": 1, "же": 1, "бы": 1, "то": 1, "это": 1,
    "его": 1, "ее": 1, "их": 1, "за": 1, "под": 1, "над": 1, "без": 1, "через": 1,
    "между": 1, "также": 1, "если": 1, "чем": 1, "все": 1, "всей": 1, "всех": 1,
    "определить": 1, "найти": 1, "вычислить": 1, "чему": 1, "какова": 1, "каков": 1,
    "какую": 1, "какой": 1, "какая": 1, "какое": 1, "какие": 1, "задача": 1,
    "задаче": 1, "задачи": 1, "задач": 1, "рисунке": 1, "рисунок": 1, "показан": 1,
    "показана": 1, "показаны": 1, "изображен": 1, "изображена": 1, "изображены": 1,
    "считая": 1, "пренебрегая": 1, "учитывая": 1, "известно": 1, "даны": 1, "дана": 1,
    "дан": 1, "определяется": 1, "равна": 1, "равен": 1, "равно": 1, "равны": 1,
    "условиях": 1, "предыдущей": 1
  };

  var form = document.getElementById("search-form");
  var input = document.getElementById("num");
  var hint = document.getElementById("hint");
  var result = document.getElementById("result");
  var resultsSection = document.getElementById("search-results");
  var resultsTitle = document.getElementById("results-title");
  var resultsList = document.getElementById("results-list");
  var title = document.getElementById("task-title");
  var recentBlock = document.getElementById("recent-block");
  var recentBox = document.getElementById("recent");
  var bodyBook = document.getElementById("body-book");
  var bookPage = document.getElementById("book-page");

  function loadIndex() {
    if (index) return Promise.resolve(index);
    if (!loadingIndex) {
      loadingIndex = fetch(INDEX_URL).then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      }).then(function (data) {
        index = data;
        return index;
      }).catch(function (e) {
        loadingIndex = null;
        throw e;
      });
    }
    return loadingIndex;
  }

  function loadTasks() {
    if (tasksMeta) return Promise.resolve(tasksMeta);
    if (!loadingTasks) {
      loadingTasks = fetch(TASKS_URL).then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      }).then(function (data) {
        tasksMeta = data;
        return tasksMeta;
      }).catch(function (e) {
        loadingTasks = null;
        throw e;
      });
    }
    return loadingTasks;
  }

  function normalizeNumber(raw) {
    var s = String(raw || "").trim().toLowerCase();
    s = s.replace(/ё/g, "е");
    var m = s.match(/^\s*(?:задача\s*)?(\d+)\s*(?:[.,]|\s)\s*(\d+)\s*\.?\s*$/);
    if (!m) return null;
    return parseInt(m[1], 10) + "." + parseInt(m[2], 10);
  }

  function getRecent() {
    try {
      var arr = JSON.parse(localStorage.getItem(LS_RECENT) || "[]");
      return Array.isArray(arr) ? arr : [];
    } catch (e) { return []; }
  }

  function addRecent(num) {
    var arr = getRecent().filter(function (x) { return x !== num; });
    arr.unshift(num);
    arr = arr.slice(0, 6);
    try { localStorage.setItem(LS_RECENT, JSON.stringify(arr)); } catch (e) {}
    renderRecent();
  }

  function renderRecent() {
    var arr = getRecent();
    recentBox.innerHTML = "";
    if (!arr.length) {
      recentBlock.classList.add("hidden");
      return;
    }
    recentBlock.classList.remove("hidden");
    arr.forEach(function (n) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "chip";
      b.textContent = n;
      b.addEventListener("click", function () { openTask(n); });
      recentBox.appendChild(b);
    });
  }

  function setHint(text, isError) {
    hint.textContent = text || "";
    hint.className = "hint" + (isError ? " error" : "");
  }

  function setCard(side, task, num) {
    var body = document.getElementById("body-" + side);
    var link = document.getElementById("link-" + side);
    var url = side === "tm" ? task.t : task.e;
    var page = side === "tm" ? task.tp : task.ep;
    var siteName = side === "tm" ? "teor-meh.ru" : "exir.ru";

    body.innerHTML = "";
    if (page) {
      link.href = page;
      link.style.visibility = "visible";
    } else {
      link.removeAttribute("href");
      link.style.visibility = "hidden";
    }
    if (!url) {
      var st = document.createElement("div");
      st.className = "status";
      st.textContent = "На " + siteName + " решения для этой задачи нет.";
      body.appendChild(st);
      return;
    }

    var status = document.createElement("div");
    status.className = "status";
    status.textContent = "Загружаем решение…";
    body.appendChild(status);

    var img = document.createElement("img");
    img.alt = "Решение задачи " + num + " с сайта " + siteName;
    img.loading = "eager";
    img.decoding = "async";
    img.referrerPolicy = "no-referrer";
    img.style.display = "none";

    img.addEventListener("load", function () {
      status.classList.add("hidden");
      img.style.display = "block";
    });
    img.addEventListener("error", function () {
      img.remove();
      status.className = "status error";
      status.innerHTML = "Не удалось загрузить картинку. " +
        (page ? '<a href="' + page + '" target="_blank" rel="noopener noreferrer">Открыть на ' + siteName + " ↗</a>" : "Попробуй позже.");
    });
    img.src = url;
    body.appendChild(img);
  }

  function makeBookImage(src, alt, cls, isLink) {
    var img = document.createElement("img");
    img.src = src;
    img.alt = alt;
    img.loading = "lazy";
    img.decoding = "async";
    img.referrerPolicy = "no-referrer";
    img.className = cls;
    if (!isLink) return img;
    var a = document.createElement("a");
    a.href = src;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.appendChild(img);
    return a;
  }

  function renderBook(num, meta) {
    var card = document.getElementById("card-book");
    bodyBook.innerHTML = "";
    if (!meta) {
      card.classList.add("hidden");
      return;
    }
    card.classList.remove("hidden");
    bookPage.textContent = "стр. " + meta.p;

    (meta.c || []).forEach(function (src, i) {
      bodyBook.appendChild(makeBookImage(src, "Условие задачи " + num + " из учебника, страница " + meta.p, "cond-img", true));
    });

    var figs = (meta.f || []).slice();
    if (!figs.length && meta.fr) figs.push(meta.fr);
    if (figs.length) {
      var lbl = document.createElement("div");
      lbl.className = "fig-label";
      lbl.textContent = "Рисунок к задаче";
      bodyBook.appendChild(lbl);
      var box = document.createElement("div");
      box.className = "book-figs";
      figs.forEach(function (src) {
        var img = makeBookImage(src, "Рисунок к задаче " + num, "fig-img", false);
        img.addEventListener("error", function () {
          if (img.parentNode) img.parentNode.removeChild(img);
          if (!box.querySelector("img")) {
            if (box.parentNode) box.parentNode.removeChild(box);
            if (lbl.parentNode) lbl.parentNode.removeChild(lbl);
          }
        });
        var a = document.createElement("a");
        a.href = src;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.appendChild(img);
        box.appendChild(a);
      });
      bodyBook.appendChild(box);
    }
  }

  function openTask(num, push) {
    Promise.all([loadIndex(), loadTasks()]).then(function (res) {
      var idx = res[0];
      var meta = res[1];
      var task = idx[num];
      if (!task) {
        result.classList.add("hidden");
        resultsSection.classList.add("hidden");
        setHint("Задача " + num + " не найдена в базе. Проверь номер (всего в базе " + Object.keys(idx).length + " задач).", true);
        return;
      }
      setHint("");
      resultsSection.classList.add("hidden");
      title.textContent = "Задача " + num;
      result.classList.remove("hidden");
      renderBook(num, meta[num]);
      setCard("tm", task, num);
      setCard("ex", task, num);
      input.value = num;
      addRecent(num);
      if (push !== false) {
        try { history.replaceState(null, "", "#" + num); } catch (e) { location.hash = num; }
      }
      result.scrollIntoView({ behavior: "smooth", block: "start" });
    }).catch(function () {
      setHint("Не удалось загрузить базу задач. Проверь подключение к интернету и обнови страницу.", true);
    });
  }

  // ---------- text search ----------
  function norm(s) {
    return String(s || "").toLowerCase().replace(/ё/g, "е");
  }

  function tokenize(text) {
    var out = [];
    var m = norm(text).match(/[а-яa-z0-9]+/g);
    if (!m) return out;
    for (var i = 0; i < m.length; i++) {
      var w = m[i];
      if (w.length < 3) continue;
      if (STOPWORDS[w]) continue;
      out.push(w);
    }
    return out;
  }

  function keyOf(tok) {
    return tok.length >= 4 ? tok.slice(0, 4) : tok;
  }

  function buildSearch() {
    if (searchBuilt || !tasksMeta) return;
    invIndex = {};
    docKeys = {};
    Object.keys(tasksMeta).forEach(function (num) {
      var toks = tokenize(tasksMeta[num].x || "");
      var seen = {};
      var set = {};
      toks.forEach(function (t) {
        var k = keyOf(t);
        if (seen[k]) return;
        seen[k] = 1;
        set[k] = 1;
        if (!invIndex[k]) invIndex[k] = {};
        invIndex[k][num] = (invIndex[k][num] || 0) + 1;
      });
      // counts: recompute matches counts (with repeats)
      var counts = {};
      toks.forEach(function (t) {
        var k = keyOf(t);
        counts[k] = (counts[k] || 0) + 1;
      });
      docKeys[num] = { set: set, counts: counts };
    });
    searchBuilt = true;
  }

  function escHtml(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function makeSnippet(text, qTokens) {
    var lower = norm(text);
    var pos = -1;
    var usedKey = null;
    for (var i = 0; i < qTokens.length; i++) {
      var key = keyOf(qTokens[i]);
      var idx = lower.indexOf(key);
      if (idx >= 0 && (pos < 0 || idx < pos)) {
        pos = idx;
        usedKey = key;
      }
    }
    if (pos < 0) pos = 0;
    var start = Math.max(0, pos - 55);
    var end = Math.min(text.length, pos + 150);
    var frag = text.slice(start, end);
    var prefix = start > 0 ? "…" : "";
    var suffix = end < text.length ? "…" : "";
    var html = escHtml(frag);
    var keys = {};
    qTokens.forEach(function (t) { keys[keyOf(t)] = 1; });
    var keyList = Object.keys(keys).sort(function (a, b) { return b.length - a.length; });
    if (keyList.length) {
      try {
        var re = new RegExp("(" + keyList.map(function (k) { return k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }).join("|") + ")[а-яa-z]*", "gi");
        html = escHtml(frag).replace(re, "<mark>$&</mark>");
      } catch (e) {}
    }
    return prefix + html + suffix;
  }

  function searchText(query) {
    return loadTasks().then(function (meta) {
      buildSearch();
      var qTokens = tokenize(query);
      if (!qTokens.length) {
        resultsSection.classList.add("hidden");
        result.classList.add("hidden");
        setHint("Слишком короткий запрос. Введи номер задачи (например, 14.1) или несколько слов из условия.", true);
        return;
      }
      var scores = {};
      var qKeys = [];
      var seen = {};
      qTokens.forEach(function (t) {
        var k = keyOf(t);
        if (seen[k]) return;
        seen[k] = 1;
        qKeys.push({ key: k, token: t });
      });
      qKeys.forEach(function (q) {
        var post = invIndex[q.key] || {};
        Object.keys(post).forEach(function (num) {
          if (!scores[num]) scores[num] = { matched: 0, tf: 0 };
          scores[num].matched += 1;
          scores[num].tf += 1 + Math.log(1 + post[num]);
        });
      });
      var nq = qKeys.length;
      var minMatch = nq <= 2 ? nq : Math.max(2, Math.ceil(nq * 0.6));
      var qNorm = norm(query).replace(/\s+/g, " ").trim();
      var results = [];
      Object.keys(scores).forEach(function (num) {
        var s = scores[num];
        if (s.matched < minMatch) return;
        var full = norm((meta[num].x || "")).replace(/\s+/g, " ");
        var phraseBonus = (qNorm.length >= 8 && full.indexOf(qNorm) >= 0) ? 4 : 0;
        var score = s.matched * 2 + (s.matched / nq) * 3 + s.tf * 0.2 + phraseBonus;
        results.push({ num: num, score: score });
      });
      results.sort(function (a, b) {
        if (b.score !== a.score) return b.score - a.score;
        var pa = meta[a.num].p, pb = meta[b.num].p;
        return String(pa).localeCompare(String(pb), "ru", { numeric: true });
      });
      var totalFound = results.length;
      results = results.slice(0, 25);

      resultsList.innerHTML = "";
      if (!results.length) {
        resultsSection.classList.add("hidden");
        result.classList.add("hidden");
        setHint("По запросу ничего не найдено. Попробуй другие слова или введи номер задачи.", true);
        return;
      }
      setHint("");
      result.classList.add("hidden");
      resultsTitle.textContent = totalFound > 25 ? ("Показаны первые 25 из " + totalFound) : ("Найдено задач: " + totalFound);
      results.forEach(function (r) {
        var num = r.num;
        var m = meta[num];
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "result-item";
        btn.innerHTML =
          '<div class="ri-head"><span class="ri-num">Задача ' + escHtml(num) + '</span>' +
          '<span class="ri-page">стр. ' + escHtml(m.p) + '</span></div>' +
          '<div class="ri-snippet">' + makeSnippet(m.x || "", qTokens) + '</div>';
        btn.addEventListener("click", function () { openTask(num); });
        resultsList.appendChild(btn);
      });
      resultsSection.classList.remove("hidden");
      resultsSection.scrollIntoView({ behavior: "smooth", block: "start" });
    }).catch(function () {
      setHint("Не удалось загрузить базу условий. Проверь подключение к интернету и обнови страницу.", true);
    });
  }

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var raw = input.value.trim();
    if (!raw) {
      setHint("Введи номер задачи (например, 14.1) или слова из условия.", true);
      input.focus();
      return;
    }
    var num = normalizeNumber(raw);
    if (num) {
      openTask(num);
    } else {
      searchText(raw);
    }
  });

  input.addEventListener("input", function () {
    if (hint.classList.contains("error")) setHint("");
  });

  window.addEventListener("hashchange", function () {
    var h = decodeURIComponent(location.hash.slice(1)).trim();
    if (!h) return;
    var num = normalizeNumber(h);
    if (num) {
      openTask(num, false);
    } else {
      input.value = h;
      searchText(h);
    }
  });

  renderRecent();

  Promise.all([loadIndex(), loadTasks()]).then(function (res) {
    var idx = res[0];
    setHint("В базе " + Object.keys(idx).length + " задач. Введи номер или слова из условия.");
    var hashRaw = decodeURIComponent(location.hash.slice(1)).trim();
    if (hashRaw) {
      var initial = normalizeNumber(hashRaw);
      if (initial) {
        input.value = initial;
        openTask(initial, false);
      } else {
        input.value = hashRaw;
        searchText(hashRaw);
      }
    }
  }).catch(function () {
    setHint("Не удалось загрузить базу задач. Проверь подключение к интернету и обнови страницу.", true);
  });

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("sw.js").catch(function () {});
    });
  }
})();
