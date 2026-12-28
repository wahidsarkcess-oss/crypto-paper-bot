// The chart page: live prices, the bot's rules drawn on them, replay of past prices and a
// practice account. Prices go straight from Binance's free public feed to this phone and are
// not stored. There is no login, no key and no way to place a real order.
"use strict";

const Chart = (() => {
  const E = Engine, STEP = E.STEP, MIN = 60e3;
  const MARKETS = {
    BTC: { name: "Bitcoin", symbol: "BTCUSDT", backup: "XBTUSD" },
    ETH: { name: "Ethereum", symbol: "ETHUSDT", backup: "ETHUSD" },
    GOLD: { name: "Gold", symbol: "PAXGUSDT", backup: "PAXGUSD" },
  };
  const SIZES = { "15m": 15 * MIN, "1h": 60 * MIN, "4h": STEP, "1d": 1440 * MIN };
  const SPEEDS = [1, 2, 5, 10];
  const FEED = "https://data-api.binance.vision/api/v3", BACKUP = "https://api.kraken.com/0/public/OHLC";
  const FIRST = Date.UTC(2017, 7, 17);
  const LEAD = 600;               // 4-hour candles read before the first one a rule is drawn on
  const PREFS = "paper-bot-chart", BOOK = "paper-bot-practice";
  const ORDER = ["breakout", "month_trend", "surge", "trend", "bounce", "dip", "panic", "funding"];
  const COSTS = { fee: 0.001, slippage: 0.001 };

  const S = { market: "BTC", size: "4h", shown: ["month_trend"], focus: "month_trend", bars: [], four: [], from: 0, source: null, change: null,
    replay: false, at: 0, playing: null, speed: 0, span: 64, back: 0, cross: null, loading: false, problem: null, misses: 0, job: 0, ticket: null, opened: null };
  let ui = null, live = load(BOOK) || E.newBook(), practice = null, found = {}, settling = false, seen = { change: 0, settle: 0 };
  Object.assign(S, pick(load(PREFS)));

  function load(key) { try { return JSON.parse(localStorage.getItem(key)); } catch (e) { return null; } }
  function keep(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* private browsing */ } }
  function pick(p) {
    const ok = {};
    if (p && MARKETS[p.market]) ok.market = p.market;
    if (p && SIZES[p.size]) ok.size = p.size;
    if (p && Array.isArray(p.shown)) { ok.shown = p.shown.filter((n) => E.RULES[n]); ok.focus = ok.shown[ok.shown.length - 1] || null; }
    return ok;
  }
  const savePrefs = () => keep(PREFS, { market: S.market, size: S.size, shown: S.shown });

  const size = () => SIZES[S.size];
  const costs = () => (data && data.chart && data.chart.costs) || COSTS;
  const last = () => (S.replay ? S.at : S.bars.length - 1);
  const now = () => (S.replay ? S.bars[S.at].t + size() : Date.now());
  const price = () => (S.bars.length ? S.bars[last()].c : null);
  const book = () => (S.replay ? practice : live);
  const cash = (x) => x.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const rs = (x) => sign(x, 1) + Math.abs(x).toFixed(1) + "R";
  const stamp = (t) => (S.size === "1d" && S.replay ? date(t, true) : `${date(t, new Date(t).getFullYear() !== new Date().getFullYear())}, ${clock(t)}`);

  // ---------------------------------------------------------------- prices
  async function get(url) {
    const stop = new AbortController(), timer = setTimeout(() => stop.abort(), 12e3);
    try {
      const r = await fetch(url, { cache: "no-store", credentials: "omit", referrerPolicy: "no-referrer", signal: stop.signal });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return await r.json();
    } finally { clearTimeout(timer); }
  }
  function tidy(rows) {
    const out = rows.map((x) => ({ t: Number(x[0]), o: Number(x[1]), h: Number(x[2]), l: Number(x[3]), c: Number(x[4]), v: Number(x[5]) }));
    if (out.some((c) => !Object.values(c).every(Number.isFinite) || !(c.l > 0) || c.l > Math.min(c.o, c.c) || c.h < Math.max(c.o, c.c))) throw new Error("impossible price");
    return out;
  }
  async function binance(market, name, extra) {
    const rows = await get(`${FEED}/klines?symbol=${MARKETS[market].symbol}&interval=${name}${extra}`);
    if (!Array.isArray(rows)) throw new Error("no prices");
    return tidy(rows);
  }
  async function range(market, name, from, to) {
    const out = [];
    for (let at = Math.max(from, FIRST), n = 0; at < to && n < 8; n++) {
      const page = await binance(market, name, `&limit=1000&startTime=${at}&endTime=${to - 1}`);
      out.push(...page);
      if (page.length < 1000) break;
      at = page[page.length - 1].t + SIZES[name];
    }
    return out;
  }
  async function kraken(market, name) {
    const d = await get(`${BACKUP}?pair=${MARKETS[market].backup}&interval=${SIZES[name] / MIN}`);
    if (d.error && d.error.length) throw new Error("no prices");
    const rows = Object.entries(d.result).find(([k]) => k !== "last")[1];
    return tidy(rows.map((x) => [x[0] * 1000, x[1], x[2], x[3], x[4], x[6]]));
  }

  // Loads what is on screen. With a moment, loads the past around it for the replay.
  async function loadPrices(moment) {
    const job = ++S.job, { market } = S, name = S.size, w = SIZES[name], today = Date.now();
    S.loading = true; S.problem = null; S.cross = null;
    status();
    let bars, four, source = "Binance", wanted;
    try {
      if (moment) {
        const from = Math.floor((moment - (name === "1d" ? 150 : 300) * w) / STEP) * STEP, to = Math.min(today, moment + (name === "1d" ? 400 : 700) * w);
        wanted = from - LEAD * STEP;
        [bars, four] = await Promise.all([range(market, name, from, to), range(market, "4h", wanted, to)]);
        bars = bars.filter((c) => c.t + w <= today);
        four = four.filter((c) => c.t + STEP <= today);
      } else {
        wanted = Math.floor(today / STEP) * STEP - 1999 * STEP;
        const both = await Promise.all([name === "4h" ? null : binance(market, name, "&limit=1000"), range(market, "4h", wanted, today)]);
        four = both[1]; bars = both[0] || four.slice();
      }
    } catch (e) {
      try {
        if (moment) throw e;
        bars = await kraken(market, name); four = []; source = "Kraken";
      } catch (x) { bars = null; }
    }
    if (job !== S.job) return false;
    S.loading = false;
    if (!bars || !bars.length) {
      S.problem = moment ? "Couldn't load prices for that day. Try a later date, or go back to live."
        : "Couldn't get live prices. Your connection may be down, or this network may block the price feed.";
      if (!moment) { S.bars = []; S.four = []; }
      status();
      return false;
    }
    // A series that starts later than asked for starts at its first trading day.
    const early = four.length && four[0].t > wanted + STEP;
    const lead = Math.min(early ? E.WARMUP : LEAD, four.length - 1);
    Object.assign(S, { bars, four, source, from: four.length ? four[lead].t : Infinity, misses: 0, back: 0 });
    return true;
  }

  function merge(list, fresh, w) {
    for (const c of fresh) {
      const end = list[list.length - 1];
      if (c.t === end.t) list[list.length - 1] = c;
      else if (c.t === end.t + w) list.push(c);
      else if (c.t > end.t) return false;             // slept through some candles
    }
    return true;
  }
  const watching = () => ui && ui.root.isConnected && !document.hidden;

  async function tick() {
    if (!watching() || S.replay || S.loading) return;
    if (!S.bars.length) { if (S.problem) return; await start(); return; }
    const job = S.job, { market } = S, name = S.size;
    try {
      let whole = true;
      if (S.source === "Kraken") { const all = await kraken(market, name); if (job === S.job) S.bars = all; } else {
        const [a, b] = await Promise.all([binance(market, name, "&limit=2"), name === "4h" ? null : binance(market, "4h", "&limit=2")]);
        if (job !== S.job) return;
        whole = merge(S.bars, a, size()) && merge(S.four, b || a, STEP);
      }
      if (job !== S.job) return;
      S.misses = 0;
      if (!whole) { await start(); return; }
      if (Date.now() - seen.change > 60e3 && S.source === "Binance") {
        seen.change = Date.now();
        const day = await get(`${FEED}/ticker/24hr?symbol=${MARKETS[market].symbol}`);
        if (job === S.job) S.change = Number(day.priceChangePercent);
      }
      touch();
      if (Date.now() - seen.settle > 60e3) await settleLive();
    } catch (e) { if (job === S.job) S.misses += 1; }
    if (job === S.job) refresh();
  }

  async function start() {
    S.change = null; seen.change = 0;
    if (await loadPrices()) { refresh(); tick(); }
  }

  // ---------------------------------------------------------------- the practice account
  // The newest price can hit a stop or target at once.
  function touch() {
    const t = live.open.find((x) => x.market === S.market), p = price();
    if (!t || p === null) return;
    t.mark = p;
    if (E.settle(live, t, { t: Date.now(), o: p, h: p, l: p, c: p }, costs())) changed();
    else keep(BOOK, live);
  }
  // Everything since the last look is checked too, minute by minute, so closing the page hides nothing.
  async function settleLive() {
    if (settling || !live.open.length) return;
    settling = true;
    seen.settle = Date.now();
    try {
      for (const t of [...live.open]) {
        for (let n = 0; n < 10 && live.open.includes(t); n++) {
          const end = Math.floor(Date.now() / MIN) * MIN, gap = end - t.seen;
          if (gap < MIN) break;
          const name = t.seen % STEP === 0 && gap > 9 * DAY ? "4h" : t.seen % SIZES["15m"] === 0 && gap > 15 * HOUR ? "15m" : "1m";
          const w = name === "1m" ? MIN : SIZES[name], next = name === "1m" && gap > 15 * HOUR ? (Math.floor(t.seen / STEP) + 1) * STEP : end;
          const list = (await binance(t.market, name, `&limit=1000&startTime=${t.seen}&endTime=${next - 1}`)).filter((c) => c.t + w <= end);
          if (!live.open.includes(t)) break;
          for (const c of list) { t.mark = c.c; if (E.settle(live, t, c, costs())) break; }
          t.seen = list.length ? list[list.length - 1].t + w : next;
        }
      }
    } catch (e) { /* looked up again at the next try */ }
    settling = false;
    changed();
  }
  function changed() { keep(BOOK, live); drawBook(); }

  // ---------------------------------------------------------------- replay
  function pause() { clearInterval(S.playing); S.playing = null; controls(); }
  function play() {
    if (S.playing) { pause(); return; }
    S.playing = setInterval(next, 500 / SPEEDS[S.speed]);
    controls();
  }
  function enter() {
    if (S.source !== "Binance" || S.bars.length < 60) return;
    const w = size(), done = S.bars.filter((c) => c.t + w <= Date.now());
    S.job += 1;
    Object.assign(S, { replay: true, bars: done, four: S.four.filter((c) => c.t + STEP <= Date.now()), at: Math.max(40, done.length - 150), back: 0, cross: null, ticket: null });
    practice = E.newBook();
    refresh();
  }
  async function jump(moment, same) {
    pause();
    S.ticket = null;
    const from = { bars: S.bars, four: S.four, from: S.from };
    if (!await loadPrices(moment)) { Object.assign(S, from); refresh(); return; }
    const w = size();
    let at = S.bars.length - 1;
    while (at > 0 && S.bars[at].t + w > moment) at -= 1;
    S.at = Math.min(S.bars.length - 1, Math.max(at, 30));
    if (!same) practice = E.newBook();
    refresh();
  }
  function exit() {
    pause();
    Object.assign(S, { replay: false, bars: [], four: [], ticket: null, back: 0, cross: null });
    practice = null;
    refresh();
    start();
  }
  function next() {
    if (!S.replay || S.loading) return;
    if (!watching()) { pause(); return; }
    if (S.at >= S.bars.length - 1) { pause(); refresh(); return; }
    S.at += 1;
    const c = S.bars[S.at];
    for (const t of [...practice.open]) { t.mark = c.c; E.settle(practice, t, c, costs()); }
    if (S.at > S.bars.length - 60) ahead();
    refresh();
  }
  // Fetches the next stretch before the replay reaches it. It stays hidden until then.
  let fetching = false;
  async function ahead() {
    const w = size(), end = S.bars[S.bars.length - 1].t + w, today = Date.now(), job = S.job;
    if (fetching || end + w > today) return;
    fetching = true;
    try {
      const to = Math.min(today, end + (S.size === "1d" ? 200 : 1000) * w);
      const [bars, four] = await Promise.all([range(S.market, S.size, end, to), range(S.market, "4h", S.four[S.four.length - 1].t + STEP, to)]);
      if (job === S.job && S.replay) { S.bars.push(...bars.filter((c) => c.t + w <= today)); S.four.push(...four.filter((c) => c.t + STEP <= today)); }
    } catch (e) { /* tried again at the next candle */ }
    fetching = false;
  }

  // ---------------------------------------------------------------- the rules on these prices
  const facts = (name) => (data && data.chart && data.chart.rules[name]) || null;
  const until = (name) => (S.market !== "GOLD" && !facts(name).unseen ? data.chart.split_t : Infinity);
  let known = "";
  function follow() {
    if (!S.bars.length || !S.four.length) { found = {}; known = ""; return; }
    const moment = now();
    const p = S.replay ? E.knownAt(S.four, S.bars.slice(0, S.at + 1), size(), moment)
      : { closed: S.four.filter((c) => c.t + STEP <= moment), running: S.four[S.four.length - 1].t + STEP > moment ? S.four[S.four.length - 1] : null };
    const key = [S.job, S.market, p.closed.length, p.running && [p.running.t, p.running.h, p.running.l, p.running.c], Boolean(data && data.chart)].join();
    if (key === known) return;
    known = key; found = {};
    if (p.closed.length <= E.WARMUP) return;
    for (const name of ORDER) {
      if (!E.RULES[name] || !facts(name)) continue;
      const r = E.follow(name, facts(name).settings, p.closed, p.running, costs(), until(name));
      r.trades = r.trades.filter((t) => t.entry_t >= S.from);
      found[name] = r;
    }
  }
  function said(name) {
    const r = found[name];
    if (!E.RULES[name]) return { text: "Can't be drawn. It needs extra trading data this page doesn't load." };
    if (S.source === "Kraken") return { text: "Not drawn on the backup prices." };
    if (!facts(name)) return { text: "Its record isn't ready yet." };
    if (!r) return { text: S.loading || (!S.bars.length && !S.problem) ? "Working it out." : "Not enough prices here to draw it." };
    if (r.ended) return { text: `Drawn only before ${date(data.chart.split_t, true)}. Replay an earlier day to see it.` };
    if (r.open && r.waiting) return { text: `Selling at the next price, bought at ${cash(r.open.entry)}`, short: "Selling at the next price", cls: "down" };
    if (r.open) return { text: `Buy open from ${cash(r.open.entry)}, now ${rs(r.open.r)}`, cls: tone(Number(r.open.r.toFixed(1))) };
    if (r.waiting) return { text: "Buy signal. It buys at the next price.", short: "Buys at the next price", cls: "up" };
    return { text: "No trade open, waiting for its signal", short: "No trade open" };
  }
  function tally(name) {
    const r = found[name];
    if (!r || !Number.isFinite(S.from) || (r.ended && !r.trades.length)) return "";
    const won = r.trades.filter((t) => t.r > 0).length, since = `since ${date(S.from, true)}`;
    return r.trades.length ? `${won} of ${r.trades.length} won here ${since}, ${rs(r.trades.reduce((a, t) => a + t.r, 0))}` : `No finished trades here ${since}`;
  }

  // ---------------------------------------------------------------- drawing the chart
  const room = () => Math.round(S.span * 0.2);
  function place(t) {                 // index of the candle that holds a moment
    let a = 0, b = S.bars.length - 1;
    if (t < S.bars[0].t) return -1;
    while (a < b) { const m = Math.ceil((a + b) / 2); if (S.bars[m].t <= t) a = m; else b = m - 1; }
    return a;
  }
  function nice(span, n) {
    const raw = span / n, p = 10 ** Math.floor(Math.log10(raw));
    return [1, 2, 2.5, 5, 10].map((m) => m * p).find((x) => x >= raw);
  }
  function paint() {
    const c = ui.canvas, box = c.getBoundingClientRect();
    if (!box.width) return;
    const ratio = window.devicePixelRatio || 1, W = box.width, H = box.height;
    if (c.width !== Math.round(W * ratio) || c.height !== Math.round(H * ratio)) { c.width = Math.round(W * ratio); c.height = Math.round(H * ratio); }
    const g = c.getContext("2d"), css = getComputedStyle(document.documentElement), ink = (n) => css.getPropertyValue("--" + n).trim();
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    g.clearRect(0, 0, W, H);
    if (!S.bars.length) return;
    const font = (px, bold) => { g.font = `${bold ? 600 : 400} ${px}px -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif`; };
    font(12, true);
    const widest = cash(S.bars[last()].h * 1.05), right = W - Math.ceil(Math.max(g.measureText(widest).width, widest.length * 7)) - 14, floor = H - 24, top = 10;
    const end = last() - S.back, slot = right / S.span, first = end - S.span + room() + 1;
    const x = (i) => (i - first + 0.5) * slot;
    const a = Math.max(0, Math.floor(first)), b = Math.min(last(), end + room());
    const list = S.bars.slice(a, b + 1);
    if (!list.length) return;
    let lo = Math.min(...list.map((k) => k.l)), hi = Math.max(...list.map((k) => k.h));
    const drawn = [];
    for (const name of S.shown) {
      const r = found[name];
      if (!r) continue;
      for (const t of r.trades) drawn.push({ ...t, name, side: "buy" });
      if (r.open && r.open.entry_t >= S.bars[0].t - 400 * STEP) drawn.push({ ...r.open, name, side: "buy", level: r.level, live: true });
    }
    for (const t of book().open.filter((k) => k.market === S.market)) drawn.push({ ...t, entry_t: t.t, mine: true, live: true });
    // Room for an open trade's prices, unless they are so far off that the candles would flatten.
    const tall = hi - lo;
    if (S.back < 8) for (const t of drawn.filter((k) => k.live)) for (const p of [t.stop, t.entry, t.target]) if (p && p > lo - tall && p < hi + tall) { lo = Math.min(lo, p); hi = Math.max(hi, p); }
    const pad = (hi - lo || hi * 0.01) * 0.09;
    lo -= pad; hi += pad;
    const base = ui.card.hidden ? floor : floor - ui.card.offsetHeight - 8;      // the card sits below the prices
    const y = (p) => base - (base - top) * (p - lo) / (hi - lo);
    const Y = (p) => Math.max(top - 8, Math.min(base + 6, y(p)));

    // grid
    font(12);
    const step = nice(hi - lo, 6), places = step >= 1 ? 0 : step >= 0.1 ? 1 : 2;
    g.lineWidth = 1; g.strokeStyle = ink("line"); g.fillStyle = ink("soft"); g.textAlign = "left"; g.textBaseline = "middle";
    const tags = [];
    for (let p = Math.ceil(lo / step) * step; p < hi; p += step) {
      const at = Math.round(y(p)) + 0.5;
      g.beginPath(); g.moveTo(0, at); g.lineTo(right, at); g.stroke();
      tags.push([p, at]);
    }
    const every = [1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128, 192, 256].find((n) => n * slot >= 74) || 512;
    g.textAlign = "center";
    for (let i = a; i <= b; i++) {
      if (i % every) continue;
      const t = S.bars[i].t, was = i >= every ? S.bars[i - every].t : 0, at = Math.round(x(i)) + 0.5;
      g.beginPath(); g.moveTo(at, top); g.lineTo(at, floor); g.stroke();
      if (at < 24 || at > right - 20) continue;
      const text = S.size === "1d" || size() * every >= DAY ? date(t) : new Date(t).toDateString() !== new Date(was).toDateString() ? date(t) : clock(t);
      g.fillText(text, at, floor + 13);
    }

    g.save();
    g.beginPath(); g.rect(0, 0, right, floor); g.clip();
    // trade boxes, behind the candles
    const wash = (color, p, q, l, w, strength) => { g.globalAlpha = strength; g.fillStyle = color; g.fillRect(l, Math.min(Y(p), Y(q)), w, Math.abs(Y(p) - Y(q))); g.globalAlpha = 1; };
    const lines = [], marks = [];
    for (const t of drawn) {
      const i = place(t.entry_t), j = t.live ? null : place(t.exit_t);
      const l = Math.max(-2, x(i) - slot / 2), r = t.live ? (S.back > room() ? x(last()) : right) : x(j) + slot / 2;
      if (r < 0 || l > right) continue;
      wash(ink("down"), t.entry, t.stop, l, r - l, t.live ? 0.2 : 0.12);
      const goal = t.target || (t.live ? null : t.exit);
      const good = goal !== null && (t.side === "buy" ? goal > t.entry : goal < t.entry);
      if (good) wash(ink("up"), t.entry, goal, l, r - l, t.live ? 0.18 : 0.13);
      if (t.live && t.target === null && !t.mine) { const p = S.bars[last()].c; if (p > t.entry) wash(ink("up"), t.entry, p, l, r - l, 0.18); }
      if (t.live) {
        const who = t.mine ? (t.side === "buy" ? "Your buy" : "Your sell") : S.shown.length > 1 ? title(t.name) : "Entry";
        lines.push([t.entry, `${who} ${cash(t.entry)}`, "text", l], [t.stop, `Stop ${cash(t.stop)}`, "down", l]);
        if (t.target) lines.push([t.target, `Target ${cash(t.target)}`, "up", l]);
        if (t.level) lines.push([t.level.price, `Sells ${t.level.side} ${cash(t.level.price)}`, "soft", l]);
      }
      if (i >= first - 1 && t.side === "buy" && !t.mine) marks.push([i, "in", title(t.name)]);
      if (j !== null && !t.mine) marks.push([j, t.reason === "stop" ? "stop" : "out", t.reason === "stop" ? "Stop" : t.reason === "target" ? "Target" : "Sold"]);
    }
    // candles: blue when the price rose, dark when it fell
    const body = Math.max(1, slot * 0.66), rise = ink("accent"), fall = ink("candle");
    for (let i = a; i <= b; i++) {
      const k = S.bars[i], mid = x(i);
      g.fillStyle = k.c >= k.o ? rise : fall;
      g.fillRect(mid - Math.max(1, Math.min(2, slot * 0.2)) / 2, y(k.h), Math.max(1, Math.min(2, slot * 0.2)), Math.max(1, y(k.l) - y(k.h)));
      g.fillRect(mid - body / 2, y(Math.max(k.o, k.c)), body, Math.max(1, Math.abs(y(k.o) - y(k.c))));
    }
    // where rules bought and sold
    font(11, true);
    g.textAlign = "center";
    const taken = [];
    for (const [i, kind, text] of marks.reverse()) {
      if (i < a || i > b) continue;
      const up = kind === "in", k = S.bars[i], at = up ? y(k.l) + 7 : y(k.h) - 7, d = up ? 1 : -1, mid = x(i);
      g.fillStyle = kind === "stop" ? ink("down") : up ? ink("up") : ink("soft");
      g.beginPath(); g.moveTo(mid, at); g.lineTo(mid - 4.5, at + 7 * d); g.lineTo(mid + 4.5, at + 7 * d); g.fill();
      const w = g.measureText(text).width + 6, ly = at + 14 * d, r = [mid - w / 2, ly - 7, mid + w / 2, ly + 7];
      if (r[0] < 0 || r[2] > right || r[1] < 0 || r[3] > floor || taken.some((q) => r[0] < q[2] && r[2] > q[0] && r[1] < q[3] && r[3] > q[1])) continue;
      taken.push(r);
      g.strokeStyle = ink("card"); g.lineWidth = 3; g.lineJoin = "round"; g.strokeText(text, mid, ly);
      g.fillText(text, mid, ly);
    }
    // entry, stop and target lines with their prices
    font(12, true);
    g.textAlign = "right"; g.setLineDash([6, 4]);
    let above = Infinity;
    for (const [p, text, color, l] of lines.filter(([q]) => q > lo && q < hi).sort((m, n) => m[0] - n[0])) {
      const at = Math.round(y(p)) + 0.5;
      g.strokeStyle = ink(color); g.lineWidth = 1.25;
      g.beginPath(); g.moveTo(Math.max(0, l), at); g.lineTo(right, at); g.stroke();
      const ly = Math.min(at - 8, above - 14), w = g.measureText(text).width;
      above = ly;
      g.globalAlpha = 0.82; g.fillStyle = ink("card"); g.fillRect(right - w - 9, ly - 7, w + 7, 14); g.globalAlpha = 1;
      g.fillStyle = ink(color); g.fillText(text, right - 5, ly);
    }
    // the newest price, and the candle being looked at
    const p = S.bars[last()].c, at = Math.round(y(p)) + 0.5;
    g.lineWidth = 1; g.strokeStyle = ink("accent"); g.setLineDash([2, 3]);
    g.beginPath(); g.moveTo(0, at); g.lineTo(right, at); g.stroke();
    if (S.cross !== null && S.cross >= a && S.cross <= b) { g.strokeStyle = ink("soft"); g.beginPath(); g.moveTo(x(S.cross), 0); g.lineTo(x(S.cross), floor); g.stroke(); }
    g.setLineDash([]);
    g.restore();
    font(12); g.textAlign = "left"; g.fillStyle = ink("soft");
    for (const [v, ty] of tags) if (Math.abs(ty - at) > 15 && ty > 6) g.fillText(v.toLocaleString("en-US", { minimumFractionDigits: places, maximumFractionDigits: places }), right + 7, ty);
    if (at > 0 && at < floor + 8) {
      g.fillStyle = ink("accent"); g.fillRect(right + 1, at - 10, W - right - 1, 20);
      g.fillStyle = ink("card"); font(12, true); g.fillText(cash(p), right + 7, at + 0.5);
    }
    S.shape = { slot, first, a, b };
  }

  function gestures(c) {
    const down = new Map();
    let from = null;
    const span = (n) => { S.span = Math.round(Math.max(20, Math.min(240, n))); };
    const limit = (n) => Math.max(0, Math.min(Math.max(0, last() - 10), n));
    const at = (e) => { const box = c.getBoundingClientRect(), i = Math.round((e.clientX - box.left) / S.shape.slot + S.shape.first - 0.5); return Math.max(S.shape.a, Math.min(S.shape.b, i)); };
    const wide = () => { const [m, n] = [...down.values()]; return Math.max(20, Math.abs(m - n)); };
    c.addEventListener("pointerdown", (e) => {
      if (!S.bars.length) return;
      try { c.setPointerCapture(e.pointerId); } catch (x) { /* already gone */ }
      down.set(e.pointerId, e.clientX);
      from = { x: e.clientX, back: S.back, span: S.span, wide: down.size === 2 ? wide() : 0, moved: down.size > 1 };
    });
    c.addEventListener("pointermove", (e) => {
      if (!S.bars.length || !S.shape) return;
      if (!down.has(e.pointerId)) { if (e.pointerType === "mouse") { S.cross = at(e); readout(); paint(); } return; }
      down.set(e.pointerId, e.clientX);
      if (down.size === 2 && from.wide) span(from.span * from.wide / wide());
      else if (down.size === 1 && (from.moved || Math.abs(e.clientX - from.x) > 6)) { from.moved = true; S.back = limit(from.back + Math.round((e.clientX - from.x) / S.shape.slot)); if (S.back > last() - S.span) older(); } else return;
      paint();
    });
    const up = (e) => {
      if (!down.delete(e.pointerId)) return;
      if (e.type === "pointerup" && from && !from.moved && S.shape) { const i = at(e); S.cross = S.cross === i ? null : i; readout(); paint(); }
      if (down.size) from = { x: [...down.values()][0], back: S.back, span: S.span, wide: 0, moved: true };
    };
    c.addEventListener("pointerup", up);
    c.addEventListener("pointercancel", up);
    c.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse" && !down.size) { S.cross = null; readout(); paint(); } });
  }
  async function older() {
    if (fetching || S.source !== "Binance" || S.bars[0].t <= FIRST + DAY) return;
    fetching = true;
    const job = S.job;
    try {
      const list = await binance(S.market, S.size, `&limit=1000&endTime=${S.bars[0].t - 1}`);
      if (job === S.job && list.length) { S.bars.unshift(...list); S.at += list.length; if (S.cross !== null) S.cross += list.length; paint(); }
    } catch (e) { /* the next drag tries again */ }
    fetching = false;
  }

  // ---------------------------------------------------------------- the words around the chart
  const put = (n, text) => { if (n.textContent !== text) n.textContent = text; };
  const show = (n, on) => { n.hidden = !on; };
  function button(cls, text, press, label) {
    const b = el("button" + (cls ? "." + cls : ""), { type: "button", "aria-label": label || null }, text);
    b.addEventListener("click", press);
    return b;
  }
  function choice(label, options, press) {
    const list = Object.entries(options).map(([k, text]) => [k, button("", text, () => press(k))]);
    const box = el("div.seg", { role: "group", "aria-label": label }, list.map((x) => x[1]));
    return { box, set: (key) => list.forEach(([k, b]) => b.setAttribute("aria-pressed", String(k === key))), lock: (on) => list.forEach(([, b]) => { b.disabled = on; }) };
  }
  const icon = (d) => svg("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, svg("path", { d }));
  const PLAY = "M7 4.5v15l12-7.5z", PAUSE = "M8 5v14M16 5v14", NEXT = "M6 5v14l9-7zM18.500 5v14", EYE = "M2.500 12S6 5.500 12 5.500 21.500 12 21.500 12 18 18.500 12 18.500 2.500 12 2.500 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z";

  function readout() {
    if (!S.bars.length) { put(ui.readout, " "); return; }
    const k = S.cross === null ? null : S.bars[S.cross];
    put(ui.readout, k ? `${stamp(k.t)}   Open ${cash(k.o)}   High ${cash(k.h)}   Low ${cash(k.l)}   Close ${cash(k.c)}` : "Tap a candle for its prices. Drag to look back.");
  }
  function status() {
    if (!ui) return;
    const p = price(), stale = S.misses > 2;
    put(ui.price, p === null ? (S.loading ? "Loading" : "No price") : "$" + cash(p));
    const change = !S.replay && S.change !== null && p !== null;
    put(ui.change, change ? `${percent(S.change, 2)} 24h` : "");
    ui.change.className = "num " + (change ? tone(S.change) : "");
    put(ui.source, S.replay && p !== null ? `Replay: ${stamp(now())}` : stale ? "Prices stopped, trying again" : S.source && p !== null ? `Live, ${S.source}` : "");
    ui.source.className = "tag" + (S.replay || stale || S.source === "Kraken" ? " warn" : "");
    show(ui.source, Boolean(ui.source.textContent));
    show(ui.gold, S.market === "GOLD");
    show(ui.problem, Boolean(S.problem));
    put(ui.problemText, S.problem || "");
    show(ui.retry, !S.replay);
    ui.plot.classList.toggle("wait", S.loading);
    for (const [b, word] of [[ui.sell, "Sell"], [ui.buy, "Buy"]]) { b.disabled = p === null || S.loading; put(b.firstChild, p === null ? "--" : cash(p)); b.setAttribute("aria-label", `Pretend ${word.toLowerCase()}`); }
  }
  function controls() {
    if (!ui) return;
    show(ui.bar, S.replay);
    show(ui.enter, !S.replay);
    ui.enter.disabled = S.source !== "Binance" || S.loading;
    ui.play.replaceChildren(icon(S.playing ? PAUSE : PLAY));
    ui.play.setAttribute("aria-label", S.playing ? "Pause" : "Play");
    put(ui.speed, SPEEDS[S.speed] + "x");
    if (S.replay && S.bars.length) {
      const d = new Date(now());
      if (document.activeElement !== ui.day) ui.day.value = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
      put(ui.end, S.at >= S.bars.length - 1 && !fetching ? "You've reached the newest finished candle." : "Later prices stay hidden, from you and from the strategies.");
    }
    show(ui.end, S.replay);
    const locked = S.replay && practice.open.length > 0;
    ui.sizes.lock(locked); ui.markets.lock(locked); ui.day.disabled = locked;
  }
  function drawRules() {
    for (const [name, row] of ui.rules) {
      const s = said(name), can = Boolean(E.RULES[name]), on = S.shown.includes(name);
      row.box.classList.toggle("off", !on);
      row.eye.disabled = !can;
      row.eye.setAttribute("aria-pressed", String(on));
      row.eye.setAttribute("aria-label", `${on ? "Hide" : "Show"} ${title(name)} on the chart`);
      put(row.state, s.text);
      row.state.className = "small " + (s.cls || "soft");
      put(row.tally, tally(name));
      put(row.past, past(name));
      row.main.setAttribute("aria-expanded", String(S.opened === name));
      show(row.more, S.opened === name);
      if (S.opened === name) details(name, row.more);
    }
    const f = S.focus && S.shown.includes(S.focus) && found[S.focus] ? S.focus : null;
    show(ui.card, Boolean(f));
    if (f) {
      const s = said(f), t = found[f].trades;
      put(ui.cardName, t.length ? `${title(f)}: ${t.filter((k) => k.r > 0).length} of ${t.length} won here` : `${title(f)}: none finished here`);
      put(ui.cardState, found[f].ended ? "Not drawn on newer prices" : s.short || s.text);
      ui.cardState.className = s.cls || "";
    }
  }
  const rate = (p) => `${p.won.toLocaleString("en-US")} of ${p.trades.toLocaleString("en-US")} won (${Math.round(100 * p.won / p.trades)}%), ${rs(p.r)}`;
  function past(name) {
    const f = facts(name);
    if (!f) return "";
    if (S.market === "GOLD") return "Never tested on gold";
    return f.unseen ? `Unseen prices: ${rate(f.unseen)}` : `Older prices: ${rate(f.older)}`;
  }
  function details(name, box) {
    const f = facts(name), t = data.tests.find((k) => k.name === name), r = found[name];
    const recent = r ? r.trades.slice(-5).reverse() : [];
    const key = [name, S.market, f ? 1 : 0, recent.map((k) => k.entry_t), r && r.trades.length, S.opened].join();
    if (box.dataset.key === key) return;
    box.dataset.key = key;
    const line = (head, p) => el("p", null, el("b", null, head), el("br"), p);
    const why = { stop: "stop", target: "target", rule: "the rule said leave", end: "older prices end here" };
    box.replaceChildren(...[
      t ? el("p", null, t.line) : null,
      name === "trend" ? el("p.soft", null, "Its target is 3 times what it risks.") : E.RULES[name] ? el("p.soft", null, "It has no fixed target. The green part shows what a trade made, or is making now.") : null,
      f ? el("p.soft", null, "Its record, on Bitcoin and Ethereum together:") : null,
      f ? line(`Prices it was tuned on, ${date(data.chart.first_t, true)} to ${date(data.chart.split_t, true)}`, `${rate(f.older)}. Account ${percent(f.older.return_pct)}.`) : null,
      f ? line(`Prices it had never seen, ${date(data.chart.split_t, true)} to ${date(time(f.tested), true)}`, f.unseen ? `${rate(f.unseen)}. Account ${percent(f.unseen.return_pct)}. This is the one that counts.` : "Never opened, because it had already lost money.") : null,
      t ? el("p", null, el("span.tag.bad", null, t.passed ? "Passed the number tests" : "Not proven to make a profit")) : null,
      recent.length ? el("div", null, el("b", null, "Newest finished trades on this chart"), recent.map((k) => el("div.between.small", null, el("span", null, `${date(k.entry_t, true)}, ${cash(k.entry)} to ${cash(k.exit)}, ${why[k.reason]}`), el("b.num." + (k.r > 0 ? "up" : "down"), null, rs(k.r))))) : null,
    ].filter(Boolean));
  }

  // ---------------------------------------------------------------- pretend buying and selling
  const number = (n) => (n.value.trim() ? Number(n.value.replace(/[,$\s]/g, "")) : NaN);
  function order() {
    const target = ui.target.value.trim() ? number(ui.target) : null;
    return E.ticket(book(), { market: S.market, side: S.ticket, usd: number(ui.usd), stop: number(ui.stop), target, t: now() }, price(), costs());
  }
  function open(side) {
    if (S.ticket === side) { S.ticket = null; drawTicket(); return; }
    S.ticket = side;
    const p = price(), i = last(), d = side === "buy" ? 1 : -1;
    const gap = Math.min(p * 0.4, Math.max(p * 0.002, 2 * E.indicators(S.bars.slice(Math.max(0, i - 100), i + 1))("atr", 14)[Math.min(100, i)]));
    ui.usd.value = String(Math.max(10, Math.min(100, Math.floor(E.free(book())))));
    ui.stop.value = (p - d * gap).toFixed(2);
    ui.target.value = (p + d * 2 * gap).toFixed(2);
    drawTicket();
    ui.ticket.scrollIntoView({ block: "nearest" });
  }
  function drawTicket() {
    show(ui.ticket, Boolean(S.ticket) && price() !== null);
    ui.sell.setAttribute("aria-expanded", String(S.ticket === "sell"));
    ui.buy.setAttribute("aria-expanded", String(S.ticket === "buy"));
    if (!S.ticket || price() === null) return;
    const a = order();
    put(ui.ticketHead, S.ticket === "buy" ? `Pretend buy: ${MARKETS[S.market].name}` : `Pretend sell: ${MARKETS[S.market].name}`);
    put(ui.ticketHelp, S.ticket === "buy" ? "You gain if the price rises." : "You gain if the price falls.");
    put(ui.sum, a.problem || `About ${money(-a.lose)} lost at the stop${a.make === null ? "" : `, about ${money(a.make)} made at the target`}, after costs.`);
    ui.sum.className = "small " + (a.problem ? "down" : "soft");
    ui.go.disabled = Boolean(a.problem);
    put(ui.go, S.ticket === "buy" ? "Place pretend buy" : "Place pretend sell");
  }
  function send() {
    const a = order();
    if (a.problem) { drawTicket(); return; }
    book().open.push({ ...a.trade, mark: price(), seen: Math.ceil(Date.now() / MIN) * MIN });
    S.ticket = null;
    if (!S.replay) keep(BOOK, live);
    refresh();
  }
  function shut(t) {
    const p = t.market === S.market && price() !== null && (S.replay || S.misses < 3) ? price() : null;
    if (p === null) return;
    E.close(book(), t, p, now(), "you", costs());
    if (!S.replay) keep(BOOK, live);
    refresh();
  }
  function drawBook() {
    if (!ui) return;
    const b = book(), key = [S.replay, S.market, b.open.map((t) => t.t + t.market), b.closed.length, b.start].join();
    const worth = E.balance(b) + b.open.reduce((a, t) => a + E.result(t, t.market === S.market && price() !== null ? price() : t.mark, costs()).pnl, 0);
    if (ui.book.dataset.key !== key) {
      ui.book.dataset.key = key;
      ui.gains = [];
      const why = { stop: "stop hit", target: "target hit", you: "you closed it" }, won = b.closed.filter((t) => t.pnl > 0).length;
      ui.worth = el("b.big.num"); ui.worthChange = el("span.num");
      const again = button("plain", "Start again with $1,000", () => {
        if (again.dataset.sure) { if (S.replay) practice = E.newBook(); else { live = E.newBook(); keep(BOOK, live); } refresh(); } else { again.dataset.sure = "1"; put(again, "Tap again to wipe this practice"); }
      });
      const side = (t) => `${t.side === "buy" ? "Bought" : "Sold"} ${MARKETS[t.market].name}`;
      ui.book.replaceChildren(...[
        el("div.between", null, el("h3", null, S.replay ? "Practice money for this replay" : "Practice money"), el("span.tag", null, "Not real")),
        el("p.worth", null, ui.worth, " ", ui.worthChange),
        el("p.soft.small", null, S.replay ? "It starts at $1,000 and is wiped when you leave the replay or pick another day." : "Kept only on this phone. It has nothing to do with the bot's own $1,000 account."),
        b.open.length ? el("div.list.inner", null, b.open.map((t) => {
          const amount = el("b.num"), here = t.market === S.market;
          ui.gains.push([t, amount]);
          return el("div", null, el("div.between", null, el("h3", null, side(t)), amount),
            el("div.soft.small", null, `${money(t.usd)} at ${cash(t.entry)}. Stop ${cash(t.stop)}${t.target === null ? ", no target" : `, target ${cash(t.target)}`}`),
            here ? button("plain", "Close this trade", () => shut(t)) : button("plain", `Open the ${MARKETS[t.market].name} chart to close it`, () => { choose({ market: t.market }); window.scrollTo(0, 0); }));
        })) : el("p.small", null, "No practice trade open. Tap Sell or Buy above to try one."),
        b.closed.length ? el("details.more.flat", null, el("summary", null, `Finished: ${won} of ${b.closed.length} won`, chevron()), el("div", null, b.closed.slice(-20).reverse().map((t) => el("div.between.small", null,
          el("span", null, `${side(t)}, ${cash(t.entry)} to ${cash(t.exit)}, ${why[t.reason]}`), el("b.num" + (tone(t.pnl) ? "." + tone(t.pnl) : ""), null, gain(t.pnl)))))) : null,
        b.closed.length || b.open.length ? again : null].filter(Boolean));
    }
    put(ui.worth, money(worth));
    const change = worth - b.start;
    put(ui.worthChange, tone(change) ? `${gain(change)} (${percent(100 * change / b.start, 2)})` : "");
    ui.worthChange.className = "num " + tone(change);
    for (const [t, n] of ui.gains) { const v = E.result(t, t.market === S.market && price() !== null ? price() : t.mark, costs()).pnl; put(n, gain(v)); n.className = "num " + tone(v); }
  }

  // ---------------------------------------------------------------- putting it together
  function refresh() {
    if (!ui) return;
    follow();
    ui.markets.set(S.market); ui.sizes.set(S.size);
    status(); controls(); drawRules(); drawTicket(); drawBook(); readout(); paint();
    const f = S.focus && found[S.focus] ? ` ${title(S.focus)}: ${said(S.focus).text}.` : "";
    ui.canvas.setAttribute("aria-label", S.bars.length ? `${MARKETS[S.market].name} price chart, ${cash(price())} dollars.${f}` : "Price chart, no prices yet");
  }
  function choose(what) {
    const moment = S.replay && S.bars.length ? now() : null;
    Object.assign(S, what, { ticket: null });
    savePrefs();
    if (moment) { S.job += 1; ui.markets.set(S.market); ui.sizes.set(S.size); jump(moment, Boolean(what.size)); return; }
    S.job += 1; S.bars = []; S.four = []; S.source = null; S.loading = false;
    refresh();
    start();
  }
  function eye(name) {
    if (S.shown.includes(name)) S.shown = S.shown.filter((n) => n !== name); else S.shown.push(name);
    S.focus = S.shown[S.shown.length - 1] || null;
    savePrefs();
    refresh();
  }
  function build() {
    const u = ui = { gains: [] };
    u.markets = choice("Market", Object.fromEntries(Object.entries(MARKETS).map(([k, m]) => [k, m.name])), (k) => { if (k !== S.market) choose({ market: k }); });
    u.sizes = choice("Candle size", { "15m": "15m", "1h": "1h", "4h": "4h", "1d": "1D" }, (k) => { if (k !== S.size) choose({ size: k }); });
    u.price = el("b.big.num"); u.change = el("span.num"); u.source = el("span.tag");
    u.gold = el("p.soft.small", null, "This is PAX Gold (PAXG), a digital coin backed by one ounce of gold. It follows the gold price, but can sit 1% or more off it.");
    u.canvas = el("canvas", { role: "img" });
    u.cardName = el("span"); u.cardState = el("b");
    u.card = el("div.chip", { "aria-hidden": "true" }, u.cardName, u.cardState, el("span", null, "Not proven"));
    u.plot = el("div.plot", null, u.canvas, u.card);
    u.readout = el("p.readout.small.soft");
    u.problemText = el("p"); u.retry = button("plain", "Try again", start);
    u.problem = el("div.alert", { role: "status" }, u.problemText, u.retry);
    const zoom = (by) => () => { S.span = Math.round(Math.max(20, Math.min(240, S.span * by))); if (S.bars.length) paint(); };
    u.enter = button("tool", ["Replay past prices"], enter);
    u.play = button("tool", "", play); u.next = button("tool", icon(NEXT), () => { pause(); next(); }, "One candle forward");
    u.speed = button("tool", "1x", () => { S.speed = (S.speed + 1) % SPEEDS.length; if (S.playing) { pause(); play(); } controls(); }, "Speed");
    u.day = el("input", { type: "date", "aria-label": "Jump to a day", min: "2017-10-01", max: new Date().toISOString().slice(0, 10) });
    u.day.addEventListener("change", () => { const [y, m, d] = u.day.value.split("-").map(Number); if (y >= 2017) { u.day.blur(); jump(Math.min(new Date(y, m - 1, d).getTime(), Date.now())); } });
    u.bar = el("div.bar", null, u.play, u.next, u.speed, u.day, button("tool", "Live", exit, "Back to live prices"));
    u.end = el("p.small.soft");
    u.sell = button("sell", [el("span.num"), el("span", null, "Sell")], () => open("sell"));
    u.buy = button("buy", [el("span.num"), el("span", null, "Buy")], () => open("buy"));
    const field = (text, attrs) => { const n = el("input", { type: "text", inputmode: "decimal", autocomplete: "off", ...attrs }); n.addEventListener("input", drawTicket); return [n, el("label", null, text, n)]; };
    const [usd, a] = field("Amount, $"), [stop, b] = field("Stop"), [target, c] = field("Target", { placeholder: "None" });
    Object.assign(u, { usd, stop, target, ticketHead: el("h3"), ticketHelp: el("p.soft.small"), sum: el("p"), go: button("go", "", send) });
    u.ticket = el("section.card.ticket", null, el("div.between", null, u.ticketHead, el("span.tag", null, "Not real")), u.ticketHelp, el("div.fields", null, a, b, c), u.sum, u.go, button("plain", "Cancel", () => { S.ticket = null; drawTicket(); }));
    u.rules = ORDER.map((name) => {
      const row = { state: el("span"), tally: el("span.small.soft"), past: el("span.small.soft"), more: el("div.why") };
      row.eye = button("eye", icon(EYE), () => eye(name));
      row.main = button("main", [el("b", null, title(name)), row.state, row.tally, row.past], () => { S.opened = S.opened === name ? null : name; drawRules(); });
      row.box = el("div.rule", null, row.eye, row.main, row.more);
      return [name, row];
    });
    u.book = el("section.card.practice");
    u.root = el("div.live", null, u.markets.box, el("div.quote", null, u.price, u.change, u.source), u.gold, u.problem,
      el("div.between.tools", null, u.sizes.box, el("div.zoom", null, button("tool", "\u2212", zoom(1.35), "Show more candles"), button("tool", "+", zoom(0.74), "Show fewer candles"))),
      u.plot, u.readout, u.enter, u.bar, u.end,
      el("div.deal", null, u.sell, u.buy), el("p.soft.small.center", null, "Sell and Buy here are practice, kept on this phone. To control the bot's own trades, open ", el("a", { href: "#trades" }, "Trades"), "."), u.ticket, u.book,
      el("h2", null, "Strategies"), el("p.soft.small", null, "None of these has been proven to make a profit. Tap the eye to draw one, or its name to see its record."),
      el("div.card.list.rules", null, u.rules.map((x) => x[1].box)),
      el("details.card.more", null, el("summary", null, "How to read this", chevron()), el("dl", null,
        el("dt", null, "Red box"), el("dd", null, "From where a trade began to its stop, the price where it gives up."),
        el("dt", null, "Green box"), el("dd", null, "The target, or what the trade made when the strategy has no target."),
        el("dt", null, "Blue and dark candles"), el("dd", null, "Blue means the price rose in that time. Dark means it fell."),
        el("dt", null, "R"), el("dd", null, "One R is the amount risked on a trade. +2R made twice that, \u22121R lost all of it. Costs are taken off."),
        el("dt", null, "Unseen prices"), el("dd", null, "Prices kept away from a strategy until its one final test. That record is the one that counts."),
        el("dt", null, "4-hour candles"), el("dd", null, "The strategies only work on 4-hour candles. Other sizes show the same trades, drawn finer or coarser."),
        el("dt", null, "Different from Rules"), el("dd", null, "Rules keeps its own score on new prices since Dec 25 2026. This chart starts further back, so the trades can differ."),
        el("dt", null, "Missed prices"), el("dd", null, "If you close the page, your practice stop and target are checked against the prices you missed when you next open this tab."),
        el("dt", null, "Where prices come from"), el("dd", null, "Binance's free public feed, straight to your phone. If it doesn't answer, Kraken's is used, without strategies or replay."))));
    gestures(u.canvas);
    new ResizeObserver(() => { if (S.bars.length) paint(); }).observe(u.plot);
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => paint());
    setInterval(tick, 5000);
  }
  function chartView() {
    if (!ui) build();
    known = "";
    // The page is put on screen just after this returns.
    setTimeout(() => { if (!ui.root.isConnected) return; refresh(); if (!S.replay) { if (S.bars.length) tick(); else if (!S.loading) start(); } settleLive(); }, 0);
    return [ui.root];
  }
  // The price right now, for the bot's own trades on the Trades page.
  async function quote(market) {
    const bars = await binance(market, "15m", "&limit=1").catch(() => kraken(market, "15m"));
    return bars[bars.length - 1].c;
  }
  return { view: chartView, quote };
})();
