/* ============================================================
   Sydney Spot the Difference — game logic
   ============================================================ */
(function () {
  "use strict";

  const LEVELS = Array.isArray(window.LEVELS) ? window.LEVELS : [];
  const CREDITS = Array.isArray(window.CREDITS) ? window.CREDITS : [];

  const CATEGORIES = window.CATEGORIES || {};

  const STORE_KEY = "sydney-spot-v1";
  const DIFF_SCORE = 100;
  const HINT_COST = 120;
  const WRONG_PENALTY = 10;   // seconds taken off the clock for a wrong tap
  const WRONG_COOLDOWN = 450; // ms: a double-tap only costs once
  const TAP_TOLERANCE = 20;   // px of finger slack around an object
  const HINTS_PER_ROUND = 3;
  const TIME_LIMIT = { 1: 300, 2: 270 }; // seconds per round (5:00 / 4:30)

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

  const defaults = {
    completed: {},
    totalTime: 0,
    lastIndex: 0,
    filter: "all",
    season: "sydney",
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
    document.body.classList.toggle("in-play", name === "play");
    if (name === "levels") renderLevelGrid();
    if (name === "home") renderHomeStats();
    if (name !== "play") stopTimer();
    window.scrollTo({ top: 0, behavior: name === "play" ? "auto" : "smooth" });
    if (name === "play") requestAnimationFrame(layoutBoard);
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
    $("#home-count").textContent = String(LEVELS.length);
    const next = nextLevelIndex();
    const btn = $("#btn-continue");
    btn.textContent = completedCount() === 0 ? "시작하기" : (next === -1 ? "다시 둘러보기" : "이어서 하기");
    $("#foot-version").textContent = "v2 · " + LEVELS.length + " scenes";
  }

  function nextLevelIndex() {
    for (let i = 0; i < LEVELS.length; i++) {
      if (!store.completed[LEVELS[i].id]) return i;
    }
    return -1;
  }

  /* ── level grid ────────────────────────────────────────── */
  let gridBuilt = false;

  const SEASON_META = {
    sydney: { label: "시즌 1", sub: "시드니" },
    daejeon: { label: "시즌 2", sub: "대전 · KAIST" },
  };

  const SEASON_IDS = LEVELS.reduce((acc, lv) => {
    const id = seasonOf(lv);
    if (!acc.includes(id)) acc.push(id);
    return acc;
  }, []);

  function seasonOf(lv) {
    return (lv && lv.season) || "sydney";
  }

  function activeSeason() {
    return SEASON_IDS.includes(store.season) ? store.season : (SEASON_IDS[0] || "sydney");
  }

  function seasonLevels() {
    const s = activeSeason();
    return LEVELS.filter((lv) => seasonOf(lv) === s);
  }

  function renderSeasonTabs() {
    const box = $("#season-tabs");
    if (!box) return;
    box.innerHTML = "";
    box.hidden = SEASON_IDS.length < 2;
    if (box.hidden) return;
    SEASON_IDS.forEach((id) => {
      const meta = SEASON_META[id] || { label: id, sub: "" };
      const list = LEVELS.filter((lv) => seasonOf(lv) === id);
      const done = list.filter((lv) => store.completed[lv.id]).length;
      const b = document.createElement("button");
      b.type = "button";
      b.className = "season-tab" + (activeSeason() === id ? " active" : "");
      b.setAttribute("role", "tab");
      b.setAttribute("aria-selected", activeSeason() === id ? "true" : "false");
      b.innerHTML =
        '<span class="season-label">' + escapeHtml(meta.label) + "</span>" +
        '<span class="season-sub">' + escapeHtml(meta.sub) + "</span>" +
        "<small>" + done + "/" + list.length + "</small>";
      b.addEventListener("click", () => {
        if (activeSeason() === id) return;
        store.season = id;
        store.filter = "all";
        saveStore();
        renderLevelGrid();
      });
      box.appendChild(b);
    });
  }

  function activeFilter() {
    const f = store.filter;
    if (f === "all" || !CATEGORIES[f]) return "all";
    return seasonLevels().some((lv) => lv.category === f) ? f : "all";
  }

  function renderFilter() {
    const box = $("#level-filter");
    box.innerHTML = "";
    const pool = seasonLevels();
    ["all"].concat(Object.keys(CATEGORIES)).forEach((k) => {
      const list = k === "all" ? pool : pool.filter((l) => l.category === k);
      if (!list.length) return;
      const done = list.filter((l) => store.completed[l.id]).length;
      const b = document.createElement("button");
      b.type = "button";
      b.className = "chip" + (activeFilter() === k ? " active" : "");
      b.setAttribute("role", "tab");
      b.setAttribute("aria-selected", activeFilter() === k ? "true" : "false");
      b.innerHTML = escapeHtml(k === "all" ? "전체" : CATEGORIES[k]) + " <small>" + done + "/" + list.length + "</small>";
      b.addEventListener("click", () => {
        store.filter = k;
        saveStore();
        renderLevelGrid();
      });
      box.appendChild(b);
    });
  }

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
          '<img src="' + lv.thumb + '" alt="' + escapeHtml(lv.name) + ' 사진" loading="lazy" decoding="async">' +
          '<div class="shade"></div>' +
          '<span class="card-badge"></span>' +
          '<span class="card-stars" data-stars></span>' +
          '<span class="card-meta">' +
          '<span><span class="landmark">' + escapeHtml(lv.name) + '</span>' +
          '<span class="round">' + escapeHtml(lv.difficulty) + " · " + lv.diffs.length + "개 차이</span></span>" +
          "</span></div>";
        card.addEventListener("click", () => startRound(i));
        frag.appendChild(card);
      });
      grid.appendChild(frag);
      gridBuilt = true;
    }
    renderSeasonTabs();
    renderFilter();
    const pool = seasonLevels();
    $("#levels-eyebrow").textContent = pool.length + " SCENES";
    const f = activeFilter();
    const season = activeSeason();
    $$(".level-card", grid).forEach((card) => {
      const lv = LEVELS[Number(card.dataset.index)];
      const rec = store.completed[lv.id];
      card.hidden = seasonOf(lv) !== season || !(f === "all" || lv.category === f);
      const badge = $(".card-badge", card);
      badge.textContent = rec ? "CLEARED" : (CATEGORIES[lv.category] || "");
      badge.classList.toggle("done", !!rec);
      card.classList.toggle("cleared", !!rec);
      card.setAttribute("aria-label", lv.name + (rec ? " · 클리어" : " · 미클리어"));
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
    penalty: 0,
    lastWrong: 0,
    score: 0,
    accumulated: 0,
    segmentStart: 0,
    paused: true,
    complete: false,
    timedOut: false,
    timerId: null,
    hintTimeout: null,
    hintMarkers: [],
    hintDiff: -1,
    msgTimer: null,
    loadingToken: 0,
  };

  const els = {
    imgA: $("#img-a"),
    imgB: $("#img-b"),
    picA: $("#pic-a"),
    picB: $("#pic-b"),
    zoomA: $("#pic-a .zoomable"),
    zoomB: $("#pic-b .zoomable"),
    markersA: $("#markers-a"),
    markersB: $("#markers-b"),
    fxA: $("#fx-a"),
    fxB: $("#fx-b"),
    board: $("#board"),
    dots: $("#diff-dots"),
    hintline: $("#diff-hintline"),
    hudTime: $("#hud-time"),
    hudScore: $("#hud-score"),
    hudHints: $("#hud-hints"),
    hintBtn: $("#btn-hint"),
    penalty: $("#hud-penalty"),
    zoomReset: $("#btn-zoom-reset"),
    loading: $("#loading"),
    timeBar: $("#time-bar"),
    timeTrack: $("#time-track"),
  };

  function roundLimit() {
    return TIME_LIMIT[(game.level && game.level.round) || 1] || 300;
  }

  // seconds on the clock used so far, wrong-tap penalties included
  function elapsed() {
    const running = game.paused || game.complete ? 0 : (Date.now() - game.segmentStart) / 1000;
    return game.accumulated + running + game.penalty;
  }

  function remaining() {
    return Math.max(0, roundLimit() - elapsed());
  }

  function renderTime() {
    const rem = remaining();
    els.hudTime.textContent = fmtTime(rem);
    const pct = roundLimit() > 0 ? (rem / roundLimit()) * 100 : 0;
    els.timeBar.style.width = pct + "%";
    els.timeTrack.classList.toggle("warn", rem <= 30 && rem > 10);
    els.timeTrack.classList.toggle("danger", rem <= 10);
    els.hudTime.classList.toggle("danger", rem <= 30);
  }

  function tick() {
    renderTime();
    if (remaining() <= 0) timeUp();
  }

  function startTimer() {
    stopTimer();
    game.segmentStart = Date.now();
    game.paused = false;
    game.timerId = setInterval(tick, 250);
    renderTime();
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
    game.timerId = setInterval(tick, 250);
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

  function setLine(html, good, ms) {
    clearTimeout(game.msgTimer);
    els.hintline.innerHTML = html;
    els.hintline.classList.toggle("good", !!good);
    if (ms) game.msgTimer = setTimeout(defaultLine, ms);
  }

  function defaultLine() {
    if (!game.level) return;
    const left = game.level.diffs.length - game.found.size;
    setLine("다른 곳 " + left + "개 남음 · 잘못 누르면 <b>-" + WRONG_PENALTY + "초</b>", false);
  }

  /* ── board layout: both photos always fit the screen ────── */
  const view = { s: 1, tx: 0, ty: 0 };
  const MAX_ZOOM = 5;
  let picW = 0;
  let picH = 0;

  function layoutBoard() {
    if (!game.level) return;
    const wrap = $(".play-wrap");
    if (!wrap || !wrap.clientHeight) return;
    const kids = Array.from(wrap.children).filter((c) => c !== els.board && c.id !== "info-card");
    const rowGap = parseFloat(getComputedStyle(wrap).rowGap) || 8;
    const fixed = kids.reduce((sum, c) => sum + c.offsetHeight, 0) + rowGap * (kids.length + 1);
    const compact = window.innerWidth <= 760;
    const infoMin = compact ? 92 : 110;
    const availH = Math.max(120, wrap.clientHeight - fixed - infoMin);
    const availW = Math.min(wrap.clientWidth, 1180);
    const ar = game.level.width / game.level.height;
    const gap = 8;

    let sw = (availH - gap) / 2 * ar;
    let sh = (availH - gap) / 2;
    if (sw > availW) { sw = availW; sh = sw / ar; }

    let pw = (availW - gap) / 2;
    let ph = pw / ar;
    if (ph > availH) { ph = availH; pw = ph * ar; }

    const stack = sw * sh >= pw * ph;
    const w = Math.floor(stack ? sw : pw);
    const h = Math.floor(stack ? sh : ph);
    els.board.className = "board " + (stack ? "stack" : "side");
    els.board.style.height = (stack ? h * 2 + gap : h) + "px";
    [els.picA, els.picB].forEach((p) => { p.style.width = w + "px"; p.style.height = h + "px"; });
    picW = w;
    picH = h;
    clampView();
    applyView();
  }

  let layoutQueued = false;
  function queueLayout() {
    if (layoutQueued) return;
    layoutQueued = true;
    requestAnimationFrame(() => { layoutQueued = false; layoutBoard(); });
  }
  window.addEventListener("resize", queueLayout);
  window.addEventListener("orientationchange", queueLayout);
  if (window.visualViewport) window.visualViewport.addEventListener("resize", queueLayout);

  /* ── shared pan / zoom (both photos move together) ─────── */
  function clampView() {
    view.s = clamp(view.s, 1, MAX_ZOOM);
    view.tx = clamp(view.tx, picW * (1 - view.s), 0);
    view.ty = clamp(view.ty, picH * (1 - view.s), 0);
  }

  function applyView() {
    const t = "translate(" + view.tx + "px," + view.ty + "px) scale(" + view.s + ")";
    els.zoomA.style.transform = t;
    els.zoomB.style.transform = t;
    els.zoomReset.hidden = view.s <= 1.02;
  }

  function resetView() {
    view.s = 1; view.tx = 0; view.ty = 0;
    applyView();
  }

  // keep the image point under (px, py) fixed while changing scale
  function zoomAt(px, py, newScale) {
    const s = clamp(newScale, 1, MAX_ZOOM);
    const k = s / view.s;
    view.tx = px - (px - view.tx) * k;
    view.ty = py - (py - view.ty) * k;
    view.s = s;
    clampView();
    applyView();
  }

  els.zoomReset.addEventListener("click", resetView);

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

  function fillInfo(lv) {
    $("#info-cat").textContent = CATEGORIES[lv.category] || "";
    $("#info-name").textContent = lv.name;
    $("#info-en").textContent = lv.en || "";
    $("#info-place").textContent = lv.place || "";
    $("#info-desc").textContent = lv.desc || "";
  }

  async function startRound(index) {
    if (!LEVELS.length) return;
    game.index = clamp(index, 0, LEVELS.length - 1);
    game.level = LEVELS[game.index];
    if (seasonOf(game.level) !== store.season) {
      store.season = seasonOf(game.level);
      saveStore();
    }
    game.found = new Set();
    game.hints = HINTS_PER_ROUND;
    game.wrong = 0;
    game.penalty = 0;
    game.lastWrong = 0;
    game.score = 0;
    game.accumulated = 0;
    game.paused = true;
    game.complete = false;
    game.timedOut = false;
    clearTimeout(game.hintTimeout);
    clearHintMarkers();

    store.lastIndex = game.index;
    saveStore();

    show("play");
    renderLevelGrid();
    const lv = game.level;
    $("#play-landmark").textContent = lv.name;
    $("#play-sub").textContent = (CATEGORIES[lv.category] || "") + " · " + lv.difficulty + " · 제한 " + fmtTime(roundLimit());
    fillInfo(lv);
    els.markersA.innerHTML = "";
    els.markersB.innerHTML = "";
    els.fxA.innerHTML = "";
    els.fxB.innerHTML = "";
    resetView();
    renderTime();
    updateHud();
    renderDots();
    defaultLine();
    layoutBoard();

    const token = ++game.loadingToken;
    els.loading.hidden = false;
    els.hintBtn.disabled = true;

    els.imgA.removeAttribute("src");
    els.imgB.removeAttribute("src");
    await Promise.all([preloadImage(lv.photo), preloadImage(lv.altered)]);
    if (token !== game.loadingToken) return;

    els.imgA.src = lv.photo;
    els.imgB.src = lv.altered;
    els.loading.hidden = true;

    // let the layout settle before the clock starts
    requestAnimationFrame(() => {
      if (token !== game.loadingToken) return;
      layoutBoard();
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

  /* ── touch / mouse input ───────────────────────────────── */
  const TAP_SLOP = 9;      // px a finger may drift and still count as a tap
  let lastMultiTouch = 0;

  function attachBoard(pic) {
    const pts = new Map();
    let gesture = null;
    let pinch = null;

    function rel(clientX, clientY) {
      const r = pic.getBoundingClientRect();
      return { x: clientX - r.left, y: clientY - r.top };
    }

    function startPinch() {
      const [a, b] = Array.from(pts.values());
      const mid = rel((a.x + b.x) / 2, (a.y + b.y) / 2);
      pinch = {
        dist: Math.hypot(a.x - b.x, a.y - b.y) || 1,
        s0: view.s, tx0: view.tx, ty0: view.ty,
        // the image point that sits under the pinch centre
        ix: (mid.x - view.tx) / view.s,
        iy: (mid.y - view.ty) / view.s,
      };
    }

    function updatePinch() {
      const [a, b] = Array.from(pts.values());
      const dist = Math.hypot(a.x - b.x, a.y - b.y) || 1;
      const mid = rel((a.x + b.x) / 2, (a.y + b.y) / 2);
      const s = clamp(pinch.s0 * dist / pinch.dist, 1, MAX_ZOOM);
      view.s = s;
      view.tx = mid.x - pinch.ix * s;
      view.ty = mid.y - pinch.iy * s;
      clampView();
      applyView();
    }

    pic.addEventListener("pointerdown", (e) => {
      if (e.pointerType === "mouse" && e.button !== 0) return;
      if (!game.level || game.complete) return;
      try { pic.setPointerCapture(e.pointerId); } catch (_) { /* ignore */ }
      pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (pts.size === 1) {
        gesture = { x: e.clientX, y: e.clientY, t: performance.now(), moved: false, multi: false };
      } else {
        if (gesture) gesture.multi = true;
        if (pts.size === 2) startPinch();
      }
    });

    pic.addEventListener("pointermove", (e) => {
      const prev = pts.get(e.pointerId);
      if (!prev) return;
      pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (pts.size >= 2 && pinch) { updatePinch(); return; }
      if (!gesture) return;
      if (!gesture.moved && Math.hypot(e.clientX - gesture.x, e.clientY - gesture.y) > TAP_SLOP) gesture.moved = true;
      if (gesture.moved && view.s > 1) {
        view.tx += e.clientX - prev.x;
        view.ty += e.clientY - prev.y;
        clampView();
        applyView();
      }
    });

    function end(e) {
      if (!pts.has(e.pointerId)) return;
      pts.delete(e.pointerId);
      if (pts.size === 0 && gesture) {
        const g = gesture;
        gesture = null;
        pinch = null;
        if (g.multi) lastMultiTouch = performance.now();
        const isTap = e.type === "pointerup" && !g.moved && !g.multi && performance.now() - g.t < 700;
        if (isTap && performance.now() - lastMultiTouch > 250) onTap(pic, e.clientX, e.clientY);
      } else if (pts.size === 1) {
        // one finger left after a pinch: keep panning, never tap
        pinch = null;
        if (gesture) { gesture.moved = true; gesture.multi = true; }
        const rest = Array.from(pts.values())[0];
        gesture = gesture || { x: rest.x, y: rest.y, t: 0, moved: true, multi: true };
      }
    }
    pic.addEventListener("pointerup", end);
    pic.addEventListener("pointercancel", end);
    pic.addEventListener("contextmenu", (e) => e.preventDefault());

    // desktop: wheel zoom around the cursor
    pic.addEventListener("wheel", (e) => {
      if (!game.level || game.complete) return;
      e.preventDefault();
      const p = rel(e.clientX, e.clientY);
      zoomAt(p.x, p.y, view.s * Math.exp(-e.deltaY * 0.0016));
    }, { passive: false });
  }

  function onTap(pic, clientX, clientY) {
    if (!game.level || game.complete || game.paused) return;
    const zoomEl = pic.querySelector(".zoomable");
    const rect = zoomEl.getBoundingClientRect();
    if (!rect.width) return;
    const x = (clientX - rect.left) / rect.width;
    const y = (clientY - rect.top) / rect.height;
    if (x < 0 || x > 1 || y < 0 || y > 1) return;

    const hit = findHit(x, y, rect);
    if (hit >= 0) { foundDiff(hit); return; }
    if (isOnFound(x, y, rect)) return; // tapping something already found is free
    const pr = pic.getBoundingClientRect();
    wrongGuess((clientX - pr.left) / pr.width, (clientY - pr.top) / pr.height);
  }

  // distance to a region in "tolerance units": <= 1 is a hit. Tolerance is in
  // screen pixels, so it stays finger-sized on phones and tightens when zoomed.
  function regionScore(r, x, y, rect) {
    const hw = (r.w || r.r) * rect.width / 2 + TAP_TOLERANCE;
    const hh = (r.h || r.r) * rect.height / 2 + TAP_TOLERANCE;
    const dx = (x - r.x) * rect.width;
    const dy = (y - r.y) * rect.height;
    if (Math.abs(dx) > hw || Math.abs(dy) > hh) return Infinity;
    return (dx * dx) / (hw * hw) + (dy * dy) / (hh * hh);
  }

  function findHit(x, y, rect) {
    let best = -1;
    let bestScore = Infinity;
    game.level.diffs.forEach((d, i) => {
      if (game.found.has(i)) return;
      (d.regions || [d]).forEach((r) => {
        const sc = regionScore(r, x, y, rect);
        if (sc < bestScore) { bestScore = sc; best = i; }
      });
    });
    return best;
  }

  function isOnFound(x, y, rect) {
    return Array.from(game.found).some((i) => {
      const d = game.level.diffs[i];
      return (d.regions || [d]).some((r) => regionScore(r, x, y, rect) < Infinity);
    });
  }

  function foundDiff(i) {
    const d = game.level.diffs[i];
    game.found.add(i);
    game.score += DIFF_SCORE;
    audio.correct();
    if (navigator.vibrate) navigator.vibrate(18);
    (d.regions || [d]).forEach((r) => { addMarker(els.markersA, r); addMarker(els.markersB, r); });

    const dot = els.dots.children[i];
    if (dot) dot.classList.add("found");

    clearHintFor(i);

    [els.picA, els.picB].forEach((p) => {
      p.classList.remove("flash-good");
      void p.offsetWidth;
      p.classList.add("flash-good");
    });

    updateHud();
    if (game.found.size === game.level.diffs.length) {
      setLine("모두 찾았어요!", true);
      finishRound();
    } else {
      setLine("찾았어요! " + escapeHtml(d.msg || "차이를 찾았어요"), true, 4200);
    }
  }

  function wrongGuess(fx, fy) {
    const now = performance.now();
    const charge = now - game.lastWrong > WRONG_COOLDOWN;
    game.lastWrong = now;

    [els.fxA, els.fxB].forEach((layer) => {
      const mark = document.createElement("span");
      mark.className = "click-x";
      mark.style.left = (fx * 100) + "%";
      mark.style.top = (fy * 100) + "%";
      layer.appendChild(mark);
      if (charge) {
        const pen = document.createElement("span");
        pen.className = "click-pen";
        pen.textContent = "-" + WRONG_PENALTY + "초";
        pen.style.left = (fx * 100) + "%";
        pen.style.top = (fy * 100) + "%";
        layer.appendChild(pen);
        setTimeout(() => pen.remove(), 950);
      }
      setTimeout(() => mark.remove(), 850);
    });

    [els.picA, els.picB].forEach((p) => {
      p.classList.remove("shake");
      void p.offsetWidth;
      p.classList.add("shake");
      setTimeout(() => p.classList.remove("shake"), 350);
    });
    if (!charge) return;

    game.wrong += 1;
    game.penalty += WRONG_PENALTY;
    audio.wrong();
    if (navigator.vibrate) navigator.vibrate([40, 30, 40]);

    els.penalty.textContent = "-" + WRONG_PENALTY + "초";
    els.penalty.classList.remove("show");
    void els.penalty.offsetWidth;
    els.penalty.classList.add("show");
    [els.hudTime].forEach((n) => { n.classList.remove("hit"); void n.offsetWidth; n.classList.add("hit"); });
    els.timeTrack.classList.remove("hit");
    void els.timeTrack.offsetWidth;
    els.timeTrack.classList.add("hit");

    renderTime();
    if (remaining() <= 0) timeUp();
  }

  function addMarker(layer, r, cls) {
    const el = document.createElement("div");
    el.className = "marker" + (cls ? " " + cls : "");
    el.style.setProperty("--mx", r.x);
    el.style.setProperty("--my", r.y);
    el.style.setProperty("--mr", r.r);
    layer.appendChild(el);
    return el;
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
    if (!game.level || game.complete || game.paused) return;
    if (game.hints <= 0) return;
    const left = game.level.diffs.map((_, i) => i).filter((i) => !game.found.has(i));
    if (!left.length) return;

    clearHintMarkers();
    const pick = left[Math.floor(Math.random() * left.length)];
    game.hintDiff = pick;
    const d = game.level.diffs[pick];
    game.hints -= 1;
    game.score = Math.max(0, game.score - HINT_COST);
    audio.hint();
    updateHud();

    (d.regions || [d]).forEach((r) => {
      [els.markersA, els.markersB].forEach((layer) => game.hintMarkers.push(addMarker(layer, r, "hint")));
    });

    game.hintTimeout = setTimeout(clearHintMarkers, 3200);
  }

  function revealMissed() {
    game.level.diffs.forEach((d, i) => {
      if (game.found.has(i)) return;
      (d.regions || [d]).forEach((r) => {
        addMarker(els.markersA, r, "missed");
        addMarker(els.markersB, r, "missed");
      });
    });
  }

  /* ── finishing ─────────────────────────────────────────── */
  function timeUp() {
    if (game.complete) return;
    game.timedOut = true;
    pauseTimer();
    game.complete = true;
    game.accumulated = Math.max(0, roundLimit() - game.penalty);
    renderTime();
    toast("시간 종료! 못 찾은 곳을 표시했어요.", 3200);
    audio.wrong();
    clearHintMarkers();
    revealMissed();
    showResultForState();
  }

  function finishRound() {
    if (game.complete) return;
    const sec = elapsed();
    pauseTimer();
    game.complete = true;
    game.accumulated = Math.max(0, sec - game.penalty);
    renderTime();
    audio.complete();
    showResultForState();
  }

  function showResultForState() {
    const sec = Math.min(roundLimit(), elapsed());
    const rem = Math.max(0, roundLimit() - sec);
    const cleared = game.found.size === game.level.diffs.length;
    const timeBonus = Math.max(0, Math.round(rem * 2.2));
    const total = Math.max(0, Math.round(game.score + (cleared ? timeBonus : 0)));

    const usedHints = HINTS_PER_ROUND - game.hints;
    let stars = 0;
    if (cleared) {
      const par = game.level.diffs.length * 40;
      stars = 1;
      if (usedHints === 0 && game.wrong <= 1 && sec <= par) stars = 3;
      else if (usedHints <= 1 && game.wrong <= 4 && sec <= par * 1.8) stars = 2;
    } else if (game.found.size >= Math.ceil(game.level.diffs.length * 0.66)) {
      stars = 1;
    }

    if (cleared) {
      const prev = store.completed[game.level.id];
      const record = {
        stars: Math.max(stars, prev ? prev.stars : 0),
        score: Math.max(total, prev ? prev.score : 0),
        time: prev ? Math.min(sec, prev.time) : sec,
      };
      store.completed[game.level.id] = record;
      store.lastIndex = Math.min(game.index + 1, LEVELS.length - 1);
    } else {
      store.lastIndex = game.index;
    }
    store.totalTime += sec;
    saveStore();

    setTimeout(() => showResult(total, timeBonus, stars, sec), game.timedOut ? 150 : 420);
  }

  function showResult(total, timeBonus, stars, sec) {
    const lv = game.level;
    const last = game.index === LEVELS.length - 1;
    const cleared = game.found.size === lv.diffs.length;
    $("#result-eyebrow").textContent = cleared ? (last ? "JOURNEY COMPLETE" : "ROUND CLEAR") : "TIME UP";
    const diffNotes = lv.diffs.map((d) => d.msg).filter(Boolean);
    $("#result-title").textContent = cleared
      ? (last ? "시드니 한 바퀴 완주!" : resultTitle(stars))
      : "시간이 끝났어요";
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

    const usedHints = HINTS_PER_ROUND - game.hints;
    let note = cleared
      ? ("차이 " + lv.diffs.length + "개를 모두 찾았습니다.")
      : ("시간 종료 · " + game.found.size + " / " + lv.diffs.length + "개를 찾았습니다.");
    if (cleared && timeBonus > 0) note += " 시간 보너스 +" + timeBonus;
    if (usedHints > 0) note += " · 힌트 " + usedHints + "회 사용";
    if (game.wrong > 0) note += " · 잘못 누름 " + game.wrong + "회 (+" + game.wrong * WRONG_PENALTY + "초)";
    $("#result-note").textContent = note;
    const list = $("#result-diffs");
    list.innerHTML = "";
    diffNotes.forEach((m, i) => {
      const li = document.createElement("li");
      li.textContent = m;
      li.className = game.found.has(i) ? "ok" : "miss";
      list.appendChild(li);
    });

    $("#btn-next").textContent = last ? "레벨 선택으로" : "다음 라운드";
    $("#btn-next").dataset.action = last ? "levels" : "next";
    $("#btn-next").hidden = !cleared;
    $("#btn-retry").hidden = cleared;
    $("#btn-retry").onclick = () => { $("#result").hidden = true; startRound(game.index); };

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
      if (!settings.hidden) { settings.hidden = true; return; }
      if (!$("#result").hidden) { $("#result").hidden = true; show("levels"); return; }
      if (!$("#pause").hidden) { $("#pause").hidden = true; resumeTimer(); return; }
      if (activeScreen === "play" && !game.complete) {
        pauseTimer();
        $("#pause").hidden = false;
      }
      return;
    }
    if (activeScreen !== "play") return;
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
    // The worker only becomes active after every file was precached
    // (cache.addAll is all-or-nothing), so "ready" really means offline-safe.
    const cachePill = $("#cache-pill");
    const showCache = (ready) => {
      cachePill.hidden = false;
      cachePill.classList.toggle("ready", ready);
      cachePill.textContent = ready ? "오프라인 준비 완료 ✓" : "오프라인 준비 중…";
    };
    if (!navigator.serviceWorker.controller) showCache(false);
    navigator.serviceWorker.ready.then(() => showCache(true)).catch(() => {});
    navigator.serviceWorker.addEventListener("message", (e) => {
      const d = e.data;
      if (d && d.type === "PRECACHE" && d.done < d.total && !navigator.serviceWorker.controller) {
        cachePill.hidden = false;
        cachePill.textContent = "오프라인 준비 중… " + Math.round(d.done / d.total * 100) + "%";
      }
    });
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
  attachBoard(els.picA);
  attachBoard(els.picB);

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
