(function () {
  "use strict";

  var INDEX_URL = "data/index.json";
  var LS_RECENT = "mesher_recent_v1";
  var index = null;
  var loadingIndex = null;

  var form = document.getElementById("search-form");
  var input = document.getElementById("num");
  var hint = document.getElementById("hint");
  var result = document.getElementById("result");
  var title = document.getElementById("task-title");
  var recentBlock = document.getElementById("recent-block");
  var recentBox = document.getElementById("recent");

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

  function normalize(raw) {
    var s = String(raw || "").trim().toLowerCase();
    s = s.replace(/ё/g, "е");
    var m = s.match(/(\d+)\s*(?:[.,]|\s)\s*(\d+)/);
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

  function openTask(num, push) {
    loadIndex().then(function (idx) {
      var task = idx[num];
      if (!task) {
        result.classList.add("hidden");
        setHint("Задача " + num + " не найдена в базе. Проверь номер (всего в базе " + Object.keys(idx).length + " задач).", true);
        return;
      }
      setHint("");
      title.textContent = "Задача " + num;
      result.classList.remove("hidden");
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

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var raw = input.value.trim();
    if (!raw) {
      setHint("Введи номер задачи, например 14.1", true);
      input.focus();
      return;
    }
    var num = normalize(raw);
    if (!num) {
      setHint("Не понял номер. Пример: 14.1 или 14 1", true);
      input.focus();
      return;
    }
    openTask(num);
  });

  input.addEventListener("input", function () {
    if (hint.classList.contains("error")) setHint("");
  });

  window.addEventListener("hashchange", function () {
    var num = normalize(decodeURIComponent(location.hash.slice(1)));
    if (num) openTask(num, false);
  });

  renderRecent();

  var initial = normalize(decodeURIComponent(location.hash.slice(1)));
  if (initial) {
    input.value = initial;
    openTask(initial, false);
  } else {
    loadIndex().then(function (idx) {
      setHint("В базе " + Object.keys(idx).length + " задач. Введи номер — покажу решения с двух сайтов.");
    }).catch(function () {});
  }

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("sw.js").catch(function () {});
    });
  }
})();
