/* ============================================================
   Sydney Spot the Difference — game logic
   ============================================================ */
(function () {
  "use strict";

  const LEVELS = Array.isArray(window.LEVELS) ? window.LEVELS : [];
  const CREDITS = Array.isArray(window.CREDITS) ? window.CREDITS : [];

  const STORE_KEY = "sydney-spot-v1";
  const DIFF_SCORE = 100;
  const HINT_COST = 120;
  const WRONG_COST = 25;
  const HINTS_PER_ROUND = 3;

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

  const defaults = {
    completed: {},
    totalTime: 0,
    lastIndex: 0,
    sound: true,
    motion: false,
    preload: true,
  };

  let store = loadStore();

  function loadStore() {
    try {
      const raw = JSON.parse(localStorage.getItem(STORE_KEY) || "null");
      if (raw && typeof raw === "object") return Object.assign({}, defaults, raw, {
        completed: raw.completed || {},
      });
    } catch (_) { /* ignore */ }
    return Object.assign({}, defaults);
  }

  function saveStore() {
    try { localStorage.setItem(STORE_KEY, JSON.stringify(store)); } catch (_) { /* ignore */ }
  }

  /* ── audio ─────────────────────────────────────────────── */
  const audio = (function () {
    let ctx = null;
    function get() {
      if (!store.sound) return null;
      if (!ctx) {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return null;
        ctx = new AC();
      }
      if (ctx.state === "suspended") ctx.resume();
      return ctx;
    }
    function tone(freq, start, dur, type, gain) {
      const c = get();
      if (!c) return;
      const t0 = c.currentTime + start;
      const osc = c.createOscillator();
      const g = c.createGain();
      osc.type = type || "sine";
      osc.frequency.setValueAtTime(freq, t0);
      g.gain.setValueAtTime(0.0001, t0);
      g.gain.exponentialRampToValueAtTime(gain || 0.18, t0 + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
      osc.connect(g).connect(c.destination);
      osc.start(t0);
      osc.stop(t0 + dur + 0.05);
    }
    return {
      correct() { tone(660, 0, 0.16, "sine", 0.16); tone(990, 0.09, 0.22, "sine", 0.13); },
      wrong() { tone(150, 0, 0.22, "sawtooth", 0.07); },
      hint() { tone(520, 0, 0.12, "triangle", 0.1); tone(390, 0.1, 0.18, "triangle", 0.08); },
      complete() {
        [523, 659, 784, 1046].forEach((f, i) => tone(f, i * 0.11, 0.34, "sine", 0.13));
      },
      tap() { tone(700, 0, 0.06, "sine", 0.06); },
    };
  })();

  /* ── small helpers ─────────────────────────────────────── */
  let toastTimer = null;
  function toast(msg, ms) {
    const el = $("#toast");
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, ms || 2600);
  }

  function fmtTime(sec) {
    sec = Math.max(0, Math.round(sec));
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    if (m >= 60) {
      const h = Math.floor(m / 60);
      return h + ":" + String(m % 60).padStart(2, "0") + ":" + String(s).padStart(2, "0");
    }
    return String(m).padStart(2, "0") + ":" + String(s).padStart(2, "0");
  }

  function fmtMinutes(sec) {
    const m = Math.round(sec / 60);
    if (m < 60) return m + "분";
    return Math.floor(m / 60) + "시간 " + (m % 60 ? (m % 60) + "분" : "");
  }

  function starString(n) {
    return "★★★".slice(0, n) + "☆☆☆".slice(0, 3 - n);
  }

  /* ── navigation ────────────────────────────────────────── */
  const screens = {
    home: $("#screen-home"),
    levels: $("#screen-levels"),
    play: $("#screen-play"),
    credits: $("#screen-credits"),
  };

  let activeScreen = "home";

  function show(name) {
    if (!screens[name]) return;
    activeScreen = name;
    Object.keys(screens).forEach((k) => screens[k].classList.toggle("active", k === name));
    if (name !== "play" && typeof closeZoom === "function" && zoom && zoom.open) closeZoom();
    if (name === "levels") renderLevelGrid();
    if (name === "home") renderHomeStats();
    if (name !== "play") stopTimer();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  $$("[data-nav]").forEach((el) => {
    el.addEventListener("click", (e) => {
      e.preventDefault();
      const target = el.getAttribute("data-nav");
      if (target === "home") stopTimer();
      show(target);
    });
  });

  /* ── home stats ────────────────────────────────────────── */
  function completedCount() {
    return Object.keys(store.completed).length;
  }

  function totalStars() {
    return Object.values(store.completed).reduce((sum, r) => sum + (r.stars || 0), 0);
  }

  function renderHomeStats() {
    $("#stat-progress").textContent = completedCount() + " / " + LEVELS.length;
    $("#stat-time").textContent = store.totalTime > 0 ? fmtMinutes(store.totalTime) : "0분";
    $("#stat-stars").textContent = totalStars() + " / " + (LEVELS.length * 3);
    const next = nextLevelIndex();
    const btn = $("#btn-continue");
    btn.textContent = completedCount() === 0 ? "시작하기" : (next === -1 ? "다시 둘러보기" : "이어서 하기");
    $("#foot-version").textContent = "v1 · " + LEVELS.length + " scenes";
  }

  function nextLevelIndex() {
    for (let i = 0; i < LEVELS.length; i++) {
      if (!store.completed[LEVELS[i].id]) return i;
    }
    return -1;
  }

  /* ── level grid ────────────────────────────────────────── */
  let gridBuilt = false;

  function renderLevelGrid() {
    const grid = $("#level-grid");
    if (!gridBuilt) {
      const frag = document.createDocumentFragment();
      LEVELS.forEach((lv, i) => {
        const card = document.createElement("button");
        card.className = "level-card";
        card.type = "button";
        card.dataset.index = String(i);
        card.innerHTML =
          '<div class="thumb">' +
          '<img src="' + lv.thumb + '" alt="' + escapeHtml(lv.landmark) + ' 사진" loading="lazy" decoding="async">' +
          '<div class="overlay"></div>' +
          '<span class="card-badge">ROUND ' + lv.round + "</span>" +
          '<span class="card-stars" data-stars></span>' +
          '<span class="card-meta">' +
          '<span><span class="landmark">' + escapeHtml(lv.landmark) + '</span>' +
          '<span class="round">' + escapeHtml(lv.difficulty) + " · " + lv.diffs.length + "개 차이</span></span>" +
          "</span></div>";
        card.addEventListener("click", () => startRound(i));
        frag.appendChild(card);
      });
      grid.appendChild(frag);
      gridBuilt = true;
    }
    $$(".level-card", grid).forEach((card) => {
      const lv = LEVELS[Number(card.dataset.index)];
      const rec = store.completed[lv.id];
      const badge = $(".card-badge", card);
      badge.textContent = rec ? "CLEARED" : "ROUND " + lv.round;
      badge.classList.toggle("done", !!rec);
      $("[data-stars]", card).textContent = rec ? starString(rec.stars) : "";
    });
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[c]));
  }

  /* ── game state ────────────────────────────────────────── */
  const game = {
    index: 0,
    level: null,
    found: new Set(),
    hints: HINTS_PER_ROUND,
    wrong: 0,
    score: 0,
    accumulated: 0,
    segmentStart: 0,
    paused: true,
    complete: false,
    timerId: null,
    hintTimeout: null,
    hintMarkers: [],
    loadingToken: 0,
  };

  const els = {
    imgA: $("#img-a"),
    imgB: $("#img-b"),
    picA: $("#pic-a"),
    picB: $("#pic-b"),
    markersA: $("#markers-a"),
    markersB: $("#markers-b"),
    fxA: $("#fx-a"),
    fxB: $("#fx-b"),
    dots: $("#diff-dots"),
    hudTime: $("#hud-time"),
    hudScore: $("#hud-score"),
    hudHints: $("#hud-hints"),
    hintBtn: $("#btn-hint"),
    loading: $("#loading"),
  };

  function elapsed() {
    if (game.paused || game.complete) return game.accumulated;
    return game.accumulated + (Date.now() - game.segmentStart) / 1000;
  }

  function startTimer() {
    stopTimer();
    game.segmentStart = Date.now();
    game.paused = false;
    game.timerId = setInterval(() => {
      els.hudTime.textContent = fmtTime(elapsed());
    }, 250);
    els.hudTime.textContent = fmtTime(elapsed());
  }

  function pauseTimer() {
    if (game.paused || game.complete) return;
    game.accumulated += (Date.now() - game.segmentStart) / 1000;
    game.paused = true;
    clearInterval(game.timerId);
    game.timerId = null;
  }

  function resumeTimer() {
    if (!game.paused || game.complete) return;
    game.segmentStart = Date.now();
    game.paused = false;
    game.timerId = setInterval(() => {
      els.hudTime.textContent = fmtTime(elapsed());
    }, 250);
  }

  function stopTimer() {
    clearInterval(game.timerId);
    game.timerId = null;
    game.paused = true;
  }

  function updateHud() {
    els.hudScore.textContent = String(Math.max(0, Math.round(game.score)));
    els.hudHints.textContent = String(game.hints);
    els.hintBtn.disabled = game.hints <= 0 || game.complete;
  }

  function renderDots() {
    const level = game.level;
    els.dots.innerHTML = "";
    for (let i = 0; i < level.diffs.length; i++) {
      const d = document.createElement("span");
      d.className = "dot" + (game.found.has(i) ? " found" : "");
      els.dots.appendChild(d);
    }
  }

  /* ── round lifecycle ───────────────────────────────────── */
  function preloadImage(src) {
    return new Promise((resolve) => {
      const img = new Image();
      img.onload = () => {
        if (img.decode) img.decode().then(resolve, resolve);
        else resolve();
      };
      img.onerror = () => resolve();
      img.src = src;
    });
  }

  async function startRound(index) {
    if (!LEVELS.length) return;
    game.index = clamp(index, 0, LEVELS.length - 1);
    game.level = LEVELS[game.index];
    game.found = new Set();
    game.hints = HINTS_PER_ROUND;
    game.wrong = 0;
    game.score = 0;
    game.accumulated = 0;
    game.paused = true;
    game.complete = false;
    clearTimeout(game.hintTimeout);
    clearHintMarkers();

    store.lastIndex = game.index;
    saveStore();

    show("play");
    renderLevelGrid();
    $("#play-landmark").textContent = game.level.landmark;
    $("#play-sub").textContent = "라운드 " + game.level.round + " · " + game.level.difficulty + " · " + game.level.diffs.length + "개 차이";
    els.markersA.innerHTML = "";
    els.markersB.innerHTML = "";
    els.fxA.innerHTML = "";
    els.fxB.innerHTML = "";
    els.hudTime.textContent = "00:00";
    updateHud();
    renderDots();

    const token = ++game.loadingToken;
    els.loading.hidden = false;
    els.hintBtn.disabled = true;

    const imgA = els.imgA;
    const imgB = els.imgB;
    imgA.removeAttribute("src");
    imgB.removeAttribute("src");
    await Promise.all([preloadImage(game.level.photo), preloadImage(game.level.altered)]);
    if (token !== game.loadingToken) return;

    imgA.src = game.level.photo;
    imgB.src = game.level.altered;
    els.loading.hidden = true;

    // small delay so the layout settles before the clock starts
    requestAnimationFrame(() => {
      if (token !== game.loadingToken) return;
      startTimer();
      updateHud();
      if (store.preload) idlePreload(game.index + 1);
    });
  }

  function idlePreload(i) {
    if (i < 0 || i >= LEVELS.length) return;
    const run = () => {
      preloadImage(LEVELS[i].photo);
      preloadImage(LEVELS[i].altered);
    };
    if ("requestIdleCallback" in window) window.requestIdleCallback(run, { timeout: 4000 });
    else setTimeout(run, 1200);
  }

  /* ── clicking ──────────────────────────────────────────── */
  function attachBoard(pic, side) {
    pic.addEventListener("pointerup", (e) => {
      if (e.button !== undefined && e.button !== 0) return;
      if (!game.level || game.complete) return;
      if (e.target.closest(".zoom-btn")) return;
      const img = pic.querySelector("img");
      const rect = img.getBoundingClientRect();
      if (!rect.width) return;
      const x = (e.clientX - rect.left) / rect.width;
      const y = (e.clientY - rect.top) / rect.height;
      if (x < 0 || x > 1 || y < 0 || y > 1) return;
      handleGuess(x, y, pic);
    });
  }

  function handleGuess(x, y, pic) {
    const level = game.level;
    const aspect = level.width / level.height;
    let hit = -1;
    for (let i = 0; i < level.diffs.length; i++) {
      if (game.found.has(i)) continue;
      const d = level.diffs[i];
      const dx = x - d.x;
      const dy = (y - d.y) / aspect;
      const dist = Math.sqrt(dx * dx + dy * dy);
      if (dist <= d.r * 1.12) { hit = i; break; }
    }

    if (hit >= 0) {
      foundDiff(hit);
    } else {
      wrongGuess(x, y, pic);
    }
  }

  function foundDiff(i) {
    const d = game.level.diffs[i];
    game.found.add(i);
    game.score += DIFF_SCORE;
    audio.correct();
    addMarker(els.markersA, d);
    addMarker(els.markersB, d);

    const dot = els.dots.children[i];
    if (dot) dot.classList.add("found");

    clearHintFor(i);

    [els.picA, els.picB].forEach((p) => {
      p.classList.remove("flash-good");
      void p.offsetWidth;
      p.classList.add("flash-good");
    });

    updateHud();

    if (game.found.size === game.level.diffs.length) finishRound();
  }

  function wrongGuess(x, y, pic) {
    game.wrong += 1;
    game.score = Math.max(0, game.score - WRONG_COST);
    audio.wrong();
    updateHud();

    const fx = pic.querySelector(".click-fx");
    const mark = document.createElement("span");
    mark.className = "click-x";
    mark.style.left = (x * 100) + "%";
    mark.style.top = (y * 100) + "%";
    fx.appendChild(mark);
    setTimeout(() => mark.remove(), 750);

    pic.classList.remove("shake");
    void pic.offsetWidth;
    pic.classList.add("shake");
    setTimeout(() => pic.classList.remove("shake"), 350);
  }

  function addMarker(layer, d) {
    const el = document.createElement("div");
    el.className = "marker";
    el.style.setProperty("--mx", d.x);
    el.style.setProperty("--my", d.y);
    el.style.setProperty("--mr", d.r);
    layer.appendChild(el);
  }

  function clearHintMarkers() {
    game.hintMarkers.forEach((m) => m.remove());
    game.hintMarkers = [];
    game.hintDiff = -1;
  }

  function clearHintFor(i) {
    if (game.hintDiff !== i) return;
    clearTimeout(game.hintTimeout);
    clearHintMarkers();
  }

  function useHint() {
    if (!game.level || game.complete) return;
    if (game.hints <= 0) return;
    const remaining = game.level.diffs.map((_, i) => i).filter((i) => !game.found.has(i));
    if (!remaining.length) return;

    clearHintMarkers();
    const pick = remaining[Math.floor(Math.random() * remaining.length)];
    game.hintDiff = pick;
    const d = game.level.diffs[pick];
    game.hints -= 1;
    game.score = Math.max(0, game.score - HINT_COST);
    audio.hint();
    updateHud();

    [els.markersA, els.markersB].forEach((layer) => {
      const el = document.createElement("div");
      el.className = "marker hint";
      el.style.setProperty("--mx", d.x);
      el.style.setProperty("--my", d.y);
      el.style.setProperty("--mr", d.r);
      layer.appendChild(el);
      game.hintMarkers.push(el);
    });
    if (zoom.open) syncZoomMarkers();

    game.hintTimeout = setTimeout(() => {
      clearHintMarkers();
      if (zoom.open) syncZoomMarkers();
    }, 3200);
    toast("힌트: 흰 점선 원을 확인하세요");
  }

  /* ── finishing ─────────────────────────────────────────── */
  function finishRound() {
    const sec = elapsed();
    pauseTimer();
    game.complete = true;
    game.accumulated = sec;
    closeZoom();
    els.hudTime.textContent = fmtTime(sec);

    const timeBonus = Math.max(0, Math.round(400 - sec * 2));
    const total = Math.max(0, Math.round(game.score + timeBonus));

    const par = game.level.diffs.length * 42;
    const usedHints = HINTS_PER_ROUND - game.hints;
    let stars = 1;
    if (usedHints === 0 && game.wrong <= 1 && sec <= par * 1.15) stars = 3;
    else if (usedHints <= 1 && game.wrong <= 4 && sec <= par * 2) stars = 2;

    const prev = store.completed[game.level.id];
    const record = {
      stars: Math.max(stars, prev ? prev.stars : 0),
      score: Math.max(total, prev ? prev.score : 0),
      time: prev ? Math.min(sec, prev.time) : sec,
    };
    store.completed[game.level.id] = record;
    store.totalTime += sec;
    store.lastIndex = Math.min(game.index + 1, LEVELS.length - 1);
    saveStore();

    audio.complete();
    setTimeout(() => showResult(total, timeBonus, stars, sec), 420);
  }

  function showResult(total, timeBonus, stars, sec) {
    const lv = game.level;
    const last = game.index === LEVELS.length - 1;
    $("#result-eyebrow").textContent = last ? "JOURNEY COMPLETE" : "ROUND CLEAR";
    $("#result-title").textContent = last ? "시드니 한 바퀴 완주!" : resultTitle(stars);
    $("#result-time").textContent = fmtTime(sec);
    $("#result-score").textContent = total.toLocaleString();
    $("#result-hints").textContent = String(HINTS_PER_ROUND - game.hints);
    $("#result-wrong").textContent = String(game.wrong);

    const starsEl = $("#result-stars");
    starsEl.innerHTML = "";
    for (let i = 0; i < 3; i++) {
      const s = document.createElement("span");
      s.className = "star" + (i < stars ? " on" : "");
      s.style.animationDelay = (0.15 + i * 0.13) + "s";
      s.innerHTML = '<svg viewBox="0 0 24 24" width="46" height="46" fill="currentColor"><path d="M12 2.6l2.9 5.9 6.5.95-4.7 4.6 1.1 6.45L12 17.45 6.2 20.5l1.1-6.45-4.7-4.6 6.5-.95z"/></svg>';
      starsEl.appendChild(s);
    }

    let note = "차이 " + lv.diffs.length + "개를 모두 찾았습니다.";
    if (timeBonus > 0) note += " 시간 보너스 +" + timeBonus;
    const usedHints = HINTS_PER_ROUND - game.hints;
    if (usedHints > 0) note += " · 힌트 " + usedHints + "회 사용";
    if (game.wrong > 0) note += " · 잘못 클릭 " + game.wrong + "회";
    $("#result-note").textContent = note;

    $("#btn-next").textContent = last ? "레벨 선택으로" : "다음 라운드";
    $("#btn-next").dataset.action = last ? "levels" : "next";

    $("#result").hidden = false;
    renderHomeStats();
    renderLevelGrid();
  }

  function resultTitle(stars) {
    if (stars === 3) return "완벽해요!";
    if (stars === 2) return "잘 찾았어요!";
    return "모두 찾았어요!";
  }

  /* ── result / pause buttons ────────────────────────────── */
  $("#btn-next").addEventListener("click", () => {
    $("#result").hidden = true;
    const action = $("#btn-next").dataset.action;
    if (action === "next" && game.index + 1 < LEVELS.length) startRound(game.index + 1);
    else show("levels");
  });
  $("#btn-result-levels").addEventListener("click", () => {
    $("#result").hidden = true;
    show("levels");
  });

  $("#btn-pause").addEventListener("click", () => {
    if (game.complete) return;
    pauseTimer();
    $("#pause").hidden = false;
  });
  $("#btn-resume-play").addEventListener("click", () => {
    $("#pause").hidden = true;
    resumeTimer();
  });
  $("#btn-restart").addEventListener("click", () => {
    $("#pause").hidden = true;
    startRound(game.index);
  });
  $("#btn-quit").addEventListener("click", () => {
    $("#pause").hidden = true;
    stopTimer();
    show("levels");
  });
  $("#btn-exit").addEventListener("click", () => {
    if (!game.complete && game.found && game.found.size > 0) {
      if (!window.confirm("이번 라운드를 그만두고 레벨 선택으로 돌아갈까요? 진행 상황은 저장되지 않습니다.")) return;
    }
    stopTimer();
    show("levels");
  });
  $("#btn-hint").addEventListener("click", useHint);

  /* ── zoom viewer ───────────────────────────────────────── */
  const zoom = {
    open: false,
    side: "a",
    scale: 1,
    x: 0,
    y: 0,
    baseW: 0,
    baseH: 0,
    pointers: new Map(),
    moved: false,
    lastDist: 0,
    lastMid: null,
    startX: 0,
    startY: 0,
  };

  const zEls = {
    root: $("#zoom"),
    stage: $("#zoom-stage"),
    wrap: $("#zoom-wrap"),
    img: $("#zoom-img"),
    markers: $("#zoom-markers"),
    fx: $("#zoom-fx"),
    scale: $("#zoom-scale"),
  };

  function openZoom(side) {
    if (!game.level) return;
    zoom.open = true;
    zoom.side = side;
    zEls.root.hidden = false;
    zEls.img.src = side === "a" ? game.level.photo : game.level.altered;
    setZoomSideUI();
    layoutZoom();
    resetZoom();
    syncZoomMarkers();
  }

  function closeZoom() {
    zoom.open = false;
    zEls.root.hidden = true;
    zoom.pointers.clear();
  }

  function setZoomSideUI() {
    $$("[data-zoom-side]").forEach((b) => b.classList.toggle("active", b.dataset.zoomSide === zoom.side));
  }

  function layoutZoom() {
    const stage = zEls.stage.getBoundingClientRect();
    if (!stage.width || !stage.height || !game.level) return;
    const aspect = game.level.width / game.level.height;
    let w = stage.width;
    let h = w / aspect;
    if (h > stage.height) { h = stage.height; w = h * aspect; }
    zoom.baseW = w;
    zoom.baseH = h;
    zEls.wrap.style.width = w + "px";
    zEls.wrap.style.height = h + "px";
  }

  function applyZoom() {
    const stage = zEls.stage.getBoundingClientRect();
    const sw = zoom.baseW * zoom.scale;
    const sh = zoom.baseH * zoom.scale;
    if (sw <= stage.width) zoom.x = (stage.width - sw) / 2;
    else zoom.x = clamp(zoom.x, stage.width - sw, 0);
    if (sh <= stage.height) zoom.y = (stage.height - sh) / 2;
    else zoom.y = clamp(zoom.y, stage.height - sh, 0);
    zEls.wrap.style.transform = "translate(" + zoom.x + "px," + zoom.y + "px) scale(" + zoom.scale + ")";
    zEls.scale.textContent = Math.round(zoom.scale * 100) + "%";
  }

  function resetZoom() {
    zoom.scale = 1;
    const stage = zEls.stage.getBoundingClientRect();
    zoom.x = (stage.width - zoom.baseW) / 2;
    zoom.y = (stage.height - zoom.baseH) / 2;
    applyZoom();
  }

  function syncZoomMarkers() {
    zEls.markers.innerHTML = "";
    if (!game.level) return;
    game.found.forEach((i) => addMarker(zEls.markers, game.level.diffs[i]));
    if (game.hintDiff >= 0 && game.hintMarkers.length) {
      const d = game.level.diffs[game.hintDiff];
      const el = document.createElement("div");
      el.className = "marker hint";
      el.style.setProperty("--mx", d.x);
      el.style.setProperty("--my", d.y);
      el.style.setProperty("--mr", d.r);
      zEls.markers.appendChild(el);
    }
  }

  function zoomPointToNorm(clientX, clientY) {
    const rect = zEls.img.getBoundingClientRect();
    return {
      x: (clientX - rect.left) / rect.width,
      y: (clientY - rect.top) / rect.height,
    };
  }

  function markInZoom(clientX, clientY) {
    if (!game.level || game.complete) return;
    const p = zoomPointToNorm(clientX, clientY);
    if (p.x < 0 || p.x > 1 || p.y < 0 || p.y > 1) return;
    const before = game.found.size;
    handleGuess(p.x, p.y, zEls.wrap);
    if (game.found.size > before) {
      syncZoomMarkers();
    } else {
      const mark = document.createElement("span");
      mark.className = "click-x";
      mark.style.left = (p.x * 100) + "%";
      mark.style.top = (p.y * 100) + "%";
      zEls.fx.appendChild(mark);
      setTimeout(() => mark.remove(), 750);
    }
  }

  zEls.stage.addEventListener("wheel", (e) => {
    if (!zoom.open) return;
    e.preventDefault();
    const stage = zEls.stage.getBoundingClientRect();
    const factor = Math.exp(-e.deltaY * 0.0015);
    const next = clamp(zoom.scale * factor, 1, 6);
    const k = next / zoom.scale;
    const mx = e.clientX - stage.left;
    const my = e.clientY - stage.top;
    zoom.x = mx - (mx - zoom.x) * k;
    zoom.y = my - (my - zoom.y) * k;
    zoom.scale = next;
    applyZoom();
  }, { passive: false });

  zEls.stage.addEventListener("pointerdown", (e) => {
    if (!zoom.open) return;
    try { zEls.stage.setPointerCapture(e.pointerId); } catch (_) { /* synthetic events */ }
    zoom.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    zoom.moved = false;
    if (zoom.pointers.size === 1) {
      zoom.startX = e.clientX;
      zoom.startY = e.clientY;
    }
    if (zoom.pointers.size === 2) {
      const pts = Array.from(zoom.pointers.values());
      zoom.lastDist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
      zoom.lastMid = { x: (pts[0].x + pts[1].x) / 2, y: (pts[0].y + pts[1].y) / 2 };
    }
  });

  zEls.stage.addEventListener("pointermove", (e) => {
    if (!zoom.open || !zoom.pointers.has(e.pointerId)) return;
    const prev = zoom.pointers.get(e.pointerId);
    const dx = e.clientX - prev.x;
    const dy = e.clientY - prev.y;
    zoom.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });

    if (zoom.pointers.size === 1) {
      if (Math.hypot(e.clientX - zoom.startX, e.clientY - zoom.startY) > 6) zoom.moved = true;
      if (zoom.moved) {
        zoom.x += dx;
        zoom.y += dy;
        applyZoom();
      }
    } else if (zoom.pointers.size === 2) {
      zoom.moved = true;
      const pts = Array.from(zoom.pointers.values());
      const dist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
      const mid = { x: (pts[0].x + pts[1].x) / 2, y: (pts[0].y + pts[1].y) / 2 };
      if (zoom.lastDist > 0) {
        const stage = zEls.stage.getBoundingClientRect();
        const next = clamp(zoom.scale * (dist / zoom.lastDist), 1, 6);
        const k = next / zoom.scale;
        zoom.x = (mid.x - stage.left) - ((mid.x - stage.left) - zoom.x) * k;
        zoom.y = (mid.y - stage.top) - ((mid.y - stage.top) - zoom.y) * k;
        zoom.x += mid.x - zoom.lastMid.x;
        zoom.y += mid.y - zoom.lastMid.y;
        zoom.scale = next;
        applyZoom();
      }
      zoom.lastDist = dist;
      zoom.lastMid = mid;
    }
  });

  function endPointer(e) {
    if (!zoom.open) return;
    const wasSingle = zoom.pointers.size === 1;
    zoom.pointers.delete(e.pointerId);
    if (zoom.pointers.size < 2) zoom.lastDist = 0;
    if (wasSingle && !zoom.moved && e.type === "pointerup") markInZoom(e.clientX, e.clientY);
  }
  zEls.stage.addEventListener("pointerup", endPointer);
  zEls.stage.addEventListener("pointercancel", endPointer);

  zEls.stage.addEventListener("dblclick", resetZoom);
  $("#zoom-close").addEventListener("click", closeZoom);
  $("#zoom-reset").addEventListener("click", resetZoom);
  $$("[data-zoom-side]").forEach((b) => {
    b.addEventListener("click", () => {
      zoom.side = b.dataset.zoomSide;
      zEls.img.src = zoom.side === "a" ? game.level.photo : game.level.altered;
      setZoomSideUI();
      syncZoomMarkers();
    });
  });
  $$(".zoom-btn").forEach((b) => b.addEventListener("click", (e) => {
    e.stopPropagation();
    openZoom(b.dataset.zoom);
  }));
  $("#btn-zoom-toggle").addEventListener("click", () => openZoom("a"));
  window.addEventListener("resize", () => {
    if (!zoom.open) return;
    const s = zoom.scale, x = zoom.x, y = zoom.y;
    layoutZoom();
    zoom.scale = s;
    zoom.x = x;
    zoom.y = y;
    applyZoom();
  });

  /* ── settings ──────────────────────────────────────────── */
  const settings = $("#settings");
  const optSound = $("#opt-sound");
  const optMotion = $("#opt-motion");
  const optPreload = $("#opt-preload");

  function syncSettingsUI() {
    optSound.checked = !!store.sound;
    optMotion.checked = !!store.motion;
    optPreload.checked = !!store.preload;
    document.documentElement.classList.toggle("motion-off", !!store.motion);
  }

  $("#btn-settings").addEventListener("click", () => {
    syncSettingsUI();
    settings.hidden = false;
  });
  $$("[data-close='settings']").forEach((b) => b.addEventListener("click", () => { settings.hidden = true; }));
  settings.addEventListener("click", (e) => { if (e.target === settings) settings.hidden = true; });
  optSound.addEventListener("change", () => { store.sound = optSound.checked; saveStore(); if (store.sound) audio.tap(); });
  optMotion.addEventListener("change", () => { store.motion = optMotion.checked; saveStore(); syncSettingsUI(); });
  optPreload.addEventListener("change", () => { store.preload = optPreload.checked; saveStore(); });

  $("#btn-reset-progress").addEventListener("click", () => {
    if (!window.confirm("모든 진행 기록과 플레이 시간을 지울까요? 되돌릴 수 없습니다.")) return;
    store = Object.assign({}, defaults, { sound: store.sound, motion: store.motion, preload: store.preload });
    saveStore();
    syncSettingsUI();
    renderHomeStats();
    renderLevelGrid();
    toast("진행 기록을 초기화했습니다");
  });

  /* ── credits ───────────────────────────────────────────── */
  function renderCredits() {
    const list = $("#credits-list");
    if (list.dataset.built) return;
    const frag = document.createDocumentFragment();
    CREDITS.forEach((c) => {
      const row = document.createElement("div");
      row.className = "credit-row";
      row.innerHTML =
        "<b>" + escapeHtml(c.landmark) + "</b>" +
        "<span>" + escapeHtml(c.title) + "</span>" +
        '<a href="' + encodeURI(c.page) + '" target="_blank" rel="noopener noreferrer">원본 보기</a>' +
        '<span class="lic">' + escapeHtml(c.artist) + " · " + escapeHtml(c.license) + "</span>";
      frag.appendChild(row);
    });
    list.appendChild(frag);
    list.dataset.built = "1";
  }
  $("#btn-credits").addEventListener("click", () => { renderCredits(); show("credits"); });

  /* ── home / levels buttons ─────────────────────────────── */
  $("#btn-continue").addEventListener("click", () => {
    const next = nextLevelIndex();
    if (next === -1) { show("levels"); return; }
    startRound(next);
  });
  $("#btn-levels").addEventListener("click", () => show("levels"));
  $("#btn-resume").addEventListener("click", () => {
    const next = nextLevelIndex();
    if (next === -1) { toast("모든 장면을 완료했어요! 아무 레벨이나 다시 골라보세요."); return; }
    startRound(next);
  });

  /* ── keyboard ──────────────────────────────────────────── */
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (zoom.open) { closeZoom(); return; }
      if (!settings.hidden) { settings.hidden = true; return; }
      if (!$("#result").hidden) { $("#result").hidden = true; show("levels"); return; }
      if (!$("#pause").hidden) { $("#pause").hidden = true; resumeTimer(); return; }
      if (activeScreen === "play" && !game.complete) {
        pauseTimer();
        $("#pause").hidden = false;
      }
      return;
    }
    if (activeScreen !== "play" || zoom.open) return;
    if (e.key === "h" || e.key === "H") useHint();
  });

  /* ── PWA ───────────────────────────────────────────────── */
  const installBtn = $("#btn-install");
  let deferredPrompt = null;

  const isStandalone = () =>
    window.matchMedia("(display-mode: standalone)").matches ||
    window.navigator.standalone === true;

  const isIOS = () =>
    /iPad|iPhone|iPod/.test(navigator.userAgent) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);

  function refreshInstallButton() {
    if (isStandalone()) { installBtn.hidden = true; return; }
    if (deferredPrompt) { installBtn.hidden = false; return; }
    if (isIOS()) {
      installBtn.hidden = false;
      installBtn.textContent = "홈 화면에 추가";
      return;
    }
    installBtn.hidden = true;
  }

  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferredPrompt = e;
    refreshInstallButton();
  });
  window.addEventListener("appinstalled", () => {
    deferredPrompt = null;
    installBtn.hidden = true;
    toast("앱이 설치되었습니다. 이제 오프라인에서도 열 수 있어요.");
  });

  installBtn.addEventListener("click", async () => {
    if (deferredPrompt) {
      deferredPrompt.prompt();
      try { await deferredPrompt.userChoice; } catch (_) { /* ignore */ }
      deferredPrompt = null;
      refreshInstallButton();
      return;
    }
    if (isIOS()) {
      toast("Safari 하단의 공유 버튼 → '홈 화면에 추가'를 눌러 설치하세요.", 5200);
      return;
    }
    toast("브라우저 메뉴에서 '앱 설치'를 선택하세요.", 4000);
  });

  const offlinePill = $("#offline-pill");
  function refreshOnline() {
    offlinePill.hidden = navigator.onLine;
  }
  window.addEventListener("online", () => { refreshOnline(); toast("다시 연결되었습니다."); });
  window.addEventListener("offline", () => { refreshOnline(); toast("오프라인 모드 · 저장된 게임은 그대로 플레이할 수 있어요."); });

  if ("serviceWorker" in navigator && location.protocol.startsWith("http")) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("sw.js").then((reg) => {
        reg.addEventListener("updatefound", () => {
          const worker = reg.installing;
          if (!worker) return;
          worker.addEventListener("statechange", () => {
            if (worker.state === "installed" && navigator.serviceWorker.controller) {
              toast("새 버전이 준비되었습니다. 새로고침하면 적용됩니다.", 5000);
            }
          });
        });
      }).catch(() => { /* offline or unsupported */ });
    });
  }

  /* ── boot ──────────────────────────────────────────────── */
  attachBoard(els.picA, "a");
  attachBoard(els.picB, "b");

  syncSettingsUI();
  refreshOnline();
  refreshInstallButton();
  renderHomeStats();
  renderLevelGrid();

  if (!LEVELS.length) {
    toast("레벨 데이터를 불러오지 못했습니다.", 6000);
  }

  // PWA shortcut: ./index.html?resume=1 jumps straight into the next uncleared round
  if (new URLSearchParams(location.search).get("resume") === "1") {
    const next = nextLevelIndex();
    if (next >= 0) {
      try { history.replaceState(null, "", location.pathname); } catch (_) { /* ignore */ }
      startRound(next);
    }
  }
})();
