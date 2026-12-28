// Paper Bot dashboard. It reads one file of the bot's own records, fetched from the project each
// time the page opens. It holds no key and can't change the bot by itself: the controls in
// control.js write an order that the owner submits on GitHub.
// The slow Bitcoin rule's page is in slow.js. The chart page is in chart.js, and the sums behind it in engine.js.
"use strict";

const HOUR = 3600e3, DAY = 24 * HOUR;
// The timer asks for a run every 4 hours, but GitHub often starts late and can skip one.
const LIMITS = { bot: { late: 10 * HOUR, stopped: 24 * HOUR }, night: { late: 36 * HOUR, stopped: 48 * HOUR } };
const COINS = { BTC: "Bitcoin", ETH: "Ethereum" };
const TITLES = { home: "Paper Bot", chart: "Chart", trades: "Trades", rules: "Watched rules", tests: "Tests", slow: "Slow Bitcoin rule" };
const SAVED = "paper-bot-records";

const owner = location.hostname.endsWith(".github.io") ? location.hostname.split(".")[0] : null;
const repo = location.pathname.split("/")[1];
const PROJECT = owner && repo ? `https://github.com/${owner}/${repo}` : null;
const FILE = "reports/dashboard.json";

let data = null, loadedAt = 0, offline = false, busy = false;

// ---------------------------------------------------------------- small helpers
function el(tag, props, ...kids) {
  const [name, ...cls] = tag.split(".");
  const n = document.createElement(name);
  if (cls.length) n.className = cls.join(" ");
  for (const [k, v] of Object.entries(props || {})) if (v !== null && v !== undefined) n.setAttribute(k, v);
  n.append(...kids.flat().filter((k) => k !== null && k !== undefined && k !== false));
  return n;
}
function svg(tag, props, ...kids) {
  const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(props || {})) n.setAttribute(k, v);
  n.append(...kids);
  return n;
}
const chevron = () => { const s = svg("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, svg("path", { d: "M9 5l7 7-7 7" })); s.setAttribute("class", "chev"); return s; };
const title = (name) => (name.charAt(0).toUpperCase() + name.slice(1)).replace(/_/g, " ");
const coin = (c) => COINS[c] || c;
const time = (s) => (s ? Date.parse(s.replace(" ", "T") + "Z") : NaN);
const plural = (n, one, many) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many || one + "s"}`;
const sign = (x, digits) => { const r = Number(x.toFixed(digits)); return r > 0 ? "+" : r < 0 ? "\u2212" : ""; };
const money = (x) => (x < 0 ? "\u2212" : "") + "$" + Math.abs(x).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const gain = (x) => sign(x, 2) + "$" + Math.abs(x).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const percent = (x, d = 1) => sign(x, d) + Math.abs(x).toFixed(d) + "%";
const score = (x) => (x < 0 && x.toFixed(2) !== "-0.00" ? "\u2212" : "") + Math.abs(x).toFixed(2);
const tone = (x) => (Number(x.toFixed(2)) > 0 ? "up" : Number(x.toFixed(2)) < 0 ? "down" : "");
const date = (ms, year) => new Date(ms).toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(year ? { year: "numeric" } : {}) });
const clock = (ms) => new Date(ms).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });

function moment(ms, now) {
  const d = new Date(ms), today = new Date(now), before = new Date(now - DAY);
  if (d.toDateString() === today.toDateString()) return `today at ${clock(ms)}`;
  if (d.toDateString() === before.toDateString()) return `yesterday at ${clock(ms)}`;
  return `${date(ms, d.getFullYear() !== today.getFullYear())} at ${clock(ms)}`;
}
function ago(ms) {
  const m = Math.max(0, Math.round(ms / 60e3));
  if (m < 1) return "just now";
  if (m < 60) return `${plural(m, "minute")} ago`;
  if (m < 48 * 60) return `${plural(Math.floor(m / 60), "hour")} ago`;
  return `${plural(Math.floor(m / 1440), "day")} ago`;
}
const link = (path, text) => (PROJECT ? el("a", { href: PROJECT + path, target: "_blank", rel: "noopener" }, text) : text);

// ---------------------------------------------------------------- is it running?
function health(kind, now) {
  const run = data.runs[kind], last = time(run.last);
  if (Number.isNaN(last)) return { level: "warn", word: "has not run yet", last: null };
  const age = now - last;
  if (age > LIMITS[kind].stopped) return { level: "bad", word: "seems to have stopped", last };
  if (run.error) return { level: "bad", word: "had a problem", last, error: run.error };
  if (age > LIMITS[kind].late) return { level: "warn", word: "is running late", last };
  return { level: "", word: "is running", last };
}

function status(now) {
  const bot = health("bot", now), night = health("night", now);
  const out = [el("p.state", null,
    el("span.dot" + (bot.level ? "." + bot.level : ""), { "aria-hidden": "true" }),
    el("span", null, el("b", null, `The bot ${bot.word}.`),
      bot.last ? ` Last check ${moment(bot.last, now)}, ${ago(now - bot.last)}.` : ""))];
  const alert = (bad, head, ...text) => out.push(el("div.alert" + (bad ? ".bad" : ""), { role: "status" }, el("b", null, head), el("p", null, ...text)));
  if (offline) alert(false, "These are saved figures", `Your phone couldn't reach GitHub just now, so this is what the bot had recorded ${moment(time(data.made), now)}.`);
  const restart = (name) => ["No prices are lost. To start it again, open ", link("/actions", "Actions on GitHub"), `, choose ${name}, then Run workflow. If you see Enable workflow, press that first.`];
  if (bot.level === "bad") alert(true, bot.error ? "The last check hit a problem" : "The paper bot has not checked in for over a day", ...(bot.error ? [`${bot.error.text} (${moment(time(bot.error.time), now)}). It tries again at the next check.`] : restart("Paper bot")));
  if (night.level === "bad") alert(true, night.error ? "Last night's update hit a problem" : "The nightly update has not run for 2 days", ...(night.error ? [`${night.error.text}. It tries again tonight.`] : restart("Night shift")));
  if (data.account.stopped) alert(false, "The stop switch is on", "Every paper trade is sold and nothing new opens until you resume it, under ", el("a", { href: "#trades" }, "Trades"), ".");
  else if (data.account.paused) alert(false, "Buying is paused", "Open trades carry on. Nothing new opens until you allow it, under ", el("a", { href: "#trades" }, "Trades"), ".");
  for (const p of (data.watch && data.watch.problems) || []) alert(true, "The rule watch has a problem", p);
  return out;
}

// ---------------------------------------------------------------- the paper trial
// Rules that failed their tests, let onto the paper account by the owner.
const listed = (names) => names.map(title).join(", ").replace(/, ([^,]*)$/, " and $1");
const failed = (name) => !data.tests.some((t) => t.name === name && t.passed);
const onTrial = (name) => Boolean(data.trial) && failed(name);
function trialCard() {
  const t = data.trial, a = data.account;
  if (!t) return null;
  const ready = t.rules.length > 0, on = ready && a.limits_approved && !a.stopped && !a.paused;
  const why = a.stopped ? "The stop switch is on, so nothing new opens." : a.paused ? "You paused buying, so nothing new opens." : !ready ? "None of its rules can be used right now, so nothing new opens."
    : "The risk folder changed since you approved it, so nothing new opens.";
  return el("section.card.trial", null,
    el("div.between", null, el("h3", null, "Paper trial"), el("span.tag.warn", null, "Failed their tests")),
    el("p.soft.small", null, on ? `${listed(t.rules)} ${t.rules.length === 1 ? "has" : "have"} been allowed to trade this account since ${date(time(t.started), true)}, even though ${t.rules.length === 1 ? "it" : "they"} failed the tests. Expect losses. A gain here proves nothing.` : why));
}

// ---------------------------------------------------------------- home
function note() {
  const a = data.account, change = a.equity - a.start, flat = !tone(change);
  const since = a.started ? ` since ${date(time(a.started))}` : "";
  return el("section.note", { "aria-label": "Paper account" },
    el("img", { src: "note.svg", alt: "", width: 300, height: 300 }),
    el("p.label", null, "Paper account"),
    el("p.money", null, money(a.equity)),
    el("p.change", null, flat ? `No change${since}` : `${gain(change)} (${percent(100 * change / a.start, 2)})${since}`),
    el("p.foot", null, "Paper money. None of it is real."));
}

function chart(now) {
  const points = data.account.history.map(([t, v]) => [time(t), v]);
  if (points.length < 2) return null;
  const W = 340, H = 116, top = 10, bottom = 106, right = W - 52;
  const values = points.map((p) => p[1]);
  const mid = (Math.min(...values) + Math.max(...values)) / 2;
  const half = Math.max((Math.max(...values) - Math.min(...values)) / 2 * 1.15, data.account.start * 0.01);
  const x = (t) => 4 + (right - 8) * (t - points[0][0]) / (points[points.length - 1][0] - points[0][0] || 1);
  const y = (v) => bottom - (bottom - top) * (v - mid + half) / (2 * half);
  const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `Paper account from ${money(values[0])} to ${money(values[values.length - 1])}` });
  for (const v of [mid + half, mid, mid - half]) {
    const label = svg("text", { x: right + 6, y: y(v) + 4 });
    label.textContent = "$" + Math.round(v).toLocaleString("en-US");
    s.append(svg("line", { class: "grid", x1: 0, x2: right, y1: y(v), y2: y(v) }), label);
  }
  s.append(svg("path", { class: "path", d: points.map((p, i) => (i ? "L" : "M") + x(p[0]).toFixed(1) + " " + y(p[1]).toFixed(1)).join("") }));
  const cross = svg("line", { class: "cross", y1: top - 6, y2: bottom + 4, visibility: "hidden" });
  const dot = svg("circle", { class: "end", r: 5 });
  s.append(cross, dot);
  const heading = el("span"), value = el("b.num");
  const show = (i, touched) => {
    const [t, v] = points[i];
    dot.setAttribute("cx", x(t)); dot.setAttribute("cy", y(v));
    cross.setAttribute("x1", x(t)); cross.setAttribute("x2", x(t));
    cross.setAttribute("visibility", touched ? "visible" : "hidden");
    heading.textContent = touched ? `${date(t)}, ${clock(t)}` : "Account at each check";
    value.textContent = touched ? money(v) : "";
  };
  const end = () => show(points.length - 1, false);
  s.addEventListener("pointermove", (e) => {
    const box = s.getBoundingClientRect(), at = (e.clientX - box.left) * W / box.width;
    let best = 0;
    points.forEach((p, i) => { if (Math.abs(x(p[0]) - at) < Math.abs(x(points[best][0]) - at)) best = i; });
    show(best, true);
  });
  for (const e of ["pointerleave", "pointerup", "pointercancel"]) s.addEventListener(e, end);
  end();
  return el("figure.card.chart", null, el("figcaption", null, heading, value), s,
    el("div.dates", { "aria-hidden": "true" }, el("span", null, date(points[0][0])), el("span", null, moment(points[points.length - 1][0], now).replace(/ at .*/, ""))));
}

function whyQuiet() {
  const a = data.account, tests = data.tests, passed = tests.filter((t) => t.passed);
  if (a.open.length || a.closed_count) return null;
  let head = "No trades yet", text;
  if (data.trial) text = a.stopped || !a.limits_approved || !data.trial.rules.length ? "The paper trial is held back for now, so nothing opens."
    : "The bot checks about every 4 hours and buys when one of the trial's rules gives a signal. That can take a while.";
  else if (!tests.length) text = "No rule has been tested yet, and an untested rule may not trade.";
  else if (!passed.length) text = `None of the ${plural(tests.length, "rule")} passed the tests, so the bot has nothing it may trade. That is the safety check doing its job.`;
  else if (!a.rules_in_use.length) text = `${plural(passed.length, "rule")} passed the number tests, but none has been allowed to trade on paper.`;
  else if (!a.limits_approved) text = "A rule is allowed, but the risk limits are not approved, so nothing opens.";
  else text = "The bot is waiting for its rule to give a signal.";
  return el("section.card.empty", null, el("h3", null, head), el("p", null, text));
}

function answer(rule) {
  const looks = (rule.seen && rule.seen.looks) || [], last = looks[looks.length - 1];
  if (!last) return { text: "Too early", cls: "" };
  return { PASS: { text: "Passed", cls: "" }, STOP: { text: "Failed", cls: ".bad" } }[last.answer] || { text: "Still watching", cls: "" };
}
const final = (rule) => ["Passed", "Failed"].includes(answer(rule).text);
function progress(rule) {
  const step = data.watch.look_every, closed = rule.seen ? rule.seen.closed : 0;
  const goal = ((rule.seen ? rule.seen.looks.length : 0) + 1) * step;
  return { closed, goal, share: Math.min(1, closed / goal) };
}
function meter(rule) {
  const p = progress(rule), fill = el("i"), bar = el("div.meter", { role: "img", "aria-label": `${p.closed} of ${p.goal} finished trades` }, fill);
  fill.style.width = `${100 * p.share}%`;
  return bar;
}

function home(now) {
  const w = data.watch, bot = health("bot", now), night = health("night", now);
  const run = (name, when, h) => el("div.between", null, el("div", null, el("div", null, name), el("div.soft.small", null, when)),
    el("div.num", null, el("div", null, h.last ? moment(h.last, now).replace(/^t/, "T").replace(/^y/, "Y") : "Not yet"), h.last ? el("div.soft.small", null, ago(now - h.last)) : null));
  const quiet = whyQuiet(), line = chart(now);
  const openNow = data.account.open;
  return [...Control.news(), ...status(now), note(), line, trialCard(),
    quiet ? el("div", null, el("h2", null, "Trades"), quiet) : el("div", null, el("h2", null, "Trades"),
      el("a.card.rowlink", { href: "#trades" }, el("div.between", null, el("span", null, `${plural(openNow.length, "open trade")}, ${data.account.closed_count.toLocaleString("en-US")} finished`), chevron()),
        el("div.soft.small", null, "Close a trade, set where it sells, pause or stop the bot"))),
    ...Slow.card(),
    w ? el("div", null, el("h2", null, "Progress of the watched rules"),
      el("div.card.list", null, w.rules.map((r) => {
        const p = progress(r), a = answer(r);
        return el("a.rowlink", { href: "#rules" }, el("div.between", null, el("h3", null, title(r.name)),
          el("span.num.soft.small", null, final(r) ? a.text : `${p.closed} of ${p.goal} trades`)), final(r) ? null : meter(r));
      }))) : null,
    el("h2", null, "The bot's checks"),
    el("div.card.list.runs", null, run("Paper bot", "Every 4 hours, often late", bot), run("Night shift", "Every night, often late", night)),
    el("p.closing", null, "A result on paper is not a promise of profit. ", PROJECT ? link("", "Open the project on GitHub") : null)];
}

// ---------------------------------------------------------------- trades
function tradeRow(name, c, amount, lines) {
  return el("div", null, el("div.between", null, el("h3", null, `${coin(c)}, ${title(name)}`),
    el("b.num" + (tone(amount) ? "." + tone(amount) : ""), null, gain(amount))), lines.filter(Boolean).map((t) => el("div.soft.small", null, t)));
}
function trades(now) {
  const a = data.account, w = data.watch;
  const empty = (head, text) => el("div.card.empty", null, el("h3", null, head), el("p", null, text));
  const span = (from, to) => `${date(time(from))} to ${date(time(to))}`;
  return [...Control.news(),
    el("p.soft", null, "These are the bot's own trades, with its $1,000 of paper money. The cost of selling comes off when a trade ends."),
    Control.bot(),
    el("h2", null, "Open now"),
    a.open.length ? el("div.card.list", null, a.open.map((t) => Control.trade(t, now)))
      : empty("Nothing is open", `The bot can hold up to ${data.limits.max_open_trades} trades at once and risks at most ${percent(100 * data.limits.risk_per_trade).replace("+", "")} of the account on each.`),
    ...Control.waitsFor(),
    el("h2", null, "Finished"),
    a.closed.length ? el("div.card.list", null, a.closed.map((t) => tradeRow(t.rule, t.coin, t.pnl, [
      `${money(t.entry)} to ${money(t.exit)}, ${span(t.opened, t.sold)}`, t.by_owner === "closed" ? "You sold this one, so it doesn't show how the rule does" : `Sold because: ${t.reason}`,
      t.by_owner === "changed" && "You changed its sell prices, so it doesn't show how the rule does", onTrial(t.rule) && "Paper trial: this rule failed its tests"])))
      : empty("No finished trades", "Each one will be listed here with what it made or lost."),
    Control.past(now),
    trialCard(),
    a.closed_count > a.closed.length ? el("p.soft.small", null, `Showing the newest ${a.closed.length} of ${a.closed_count}. The rest are on GitHub.`) : null,
    w ? el("p.closing", null, data.trial ? "The watch keeps its own separate score, under " : "The watched rules place no trades. What they would have done is under ", el("a", { href: "#rules" }, "Rules"), ".") : null];
}

// ---------------------------------------------------------------- watched rules
function ruleCard(r) {
  const a = answer(r), p = progress(r), s = r.seen;
  const fact = (name, value, cls) => el("div", null, el("dt", null, name), el("dd.num" + (cls ? "." + cls : ""), null, value));
  return el("section.card", null,
    el("div.between", null, el("h3", null, title(r.name)), el("span.tag" + a.cls, null, a.text)),
    el("p.soft.small", null, r.line),
    final(r) ? null : meter(r),
    final(r) ? null : el("div.soft.small", null, `${p.closed} of ${p.goal} trades to ${p.goal > data.watch.look_every ? "the next" : "the first"} decision`),
    s ? el("dl.facts", null, fact("Open now", String(s.open)), fact("Result so far", percent(s.return_pct, 2), tone(s.return_pct)),
      fact("Proof score", score(s.t_stat))) : null,
    s && s.looks.length ? el("ul.looks", null, s.looks.map((x) => el("li", null,
      `At ${x.trades} trades, ${date(time(x.date), true)}: ${{ PASS: "passed", STOP: "failed" }[x.answer] || "keep watching"}, ${percent(x.return_pct)}, proof score ${score(x.t_stat)}`))) : null);
}
function rules(now) {
  const w = data.watch;
  if (!w) return [el("div.card.empty", null, el("h3", null, "No rules are being watched"), el("p", null, "Nothing to show here yet."))];
  const start = time(w.start), step = w.look_every;
  const fresh = !w.candles;
  return [el("p.soft", null, `The bot follows ${plural(w.rules.length, "rule")} on new prices from ${date(start, true)}, each with its own pretend ${money(w.money).replace(".00", "")}. ${data.trial ? "This score is separate from the paper trial, where they share one account, so the figures will differ." : "It places no trades for them."}`),
    fresh ? el("div.card.empty", null, el("h3", null, "No figures yet"), el("p", null, "The watch has only just begun. Figures appear after the nightly update has new prices to work with."))
      : el("p.soft.small", null, `Updated ${moment(time(w.updated), now)}, from ${plural(w.candles, "price candle")} of 4 hours each.`),
    ...w.rules.map(ruleCard),
    el("p.closing", null, "Figures between decisions are for interest only and decide nothing."),
    w.trades.length ? el("details.card.more", null, el("summary", null, "What they would have traded", chevron()),
      el("div", null, w.trades.map((t) => tradeRow(t.rule, t.coin, Number(t.result_usd), [`${date(time(t.bought))} to ${date(time(t.sold))}, ${t.why_sold}`])))) : null,
    el("details.card.more", null, el("summary", null, "How a rule is judged", chevron()),
      el("dl", null,
        el("dt", null, "When"), el("dd", null, `After every ${step} finished trades, and one last time on ${date(time(w.final), true)}.`),
        el("dt", null, "Passed"), el("dd", null, `It made money after costs, its proof score is above ${w.min_t}, and it clears the checks for luck and mistakes.`),
        el("dt", null, "Failed"), el("dd", null, "It lost money, its proof score is zero or below, or it has not passed by the last day."),
        el("dt", null, "Still watching"), el("dd", null, "Anything in between."),
        el("dt", null, "Proof score"), el("dd", null, "Statisticians call it a t-stat. The higher it is, the less likely the result is luck."),
        el("dt", null, "After a pass"), el("dd", null, "Nothing starts by itself. A rule still needs another check and your own yes."))) ];
}

// ---------------------------------------------------------------- tests
function tests() {
  const list = data.tests, passed = list.filter((t) => t.passed).length;
  if (!list.length) return [el("div.card.empty", null, el("h3", null, "No tests yet"), el("p", null, "Results appear here once a rule has been tested."))];
  const cell = (p) => (p ? el("span.num", null, percent(p.return_pct)) : el("span.none", null, "Not tried"));
  const part = (name, p) => el("p.soft", null, p ? `${name}: ${plural(p.trades, "trade")}, ${percent(p.return_pct)}, proof score ${score(p.t_stat)}.` : `${name}: not tried, because the rule had already lost money on the older ones.`);
  const order = [...list].sort((a, b) => b.passed - a.passed || (b.unseen ? b.unseen.return_pct : -1e9) - (a.unseen ? a.unseen.return_pct : -1e9) || b.older.return_pct - a.older.return_pct);
  return [el("p", null, el("b", null, `${passed} of ${list.length} rules passed.`), " Each was tuned on older prices. If it made money there, it got one try on newer prices it had never seen."),
    el("p.soft", null, "The unseen column is the one that counts. A big number on older prices often means the rule was fitted to the past."),
    data.trial ? el("p.soft", null, "The paper trial doesn't change any result here. Its rules still count as failed.") : null,
    el("div.card.tests", null,
      el("div.grid4.head", null, el("span", null, "Rule"), el("span", null, "Older prices"), el("span", null, "Unseen prices"), el("span")),
      order.map((t) => el("details", null,
        el("summary.grid4", null, el("span.name", null, title(t.name)), cell(t.older), cell(t.unseen), chevron()),
        el("div.why", null, el("p", null, t.line), part("Older prices", t.older), part("Unseen prices", t.unseen),
          el("p.soft", null, `${t.passed ? "Passed" : "Failed"}: ${t.reason.replace(/t-stat/g, "proof score").replace(/deflated Sharpe/g, "luck check").replace("first 70%", "older prices").replace("; unseen prices not opened", "")}.`))))),
    el("p.closing", null, "Returns are after costs, on a pretend $1,000. Tap a rule to see why it passed or failed.")];
}

// ---------------------------------------------------------------- drawing and loading
const VIEWS = { home, chart: () => Chart.view(), trades, rules, tests, slow: (now) => Slow.view(now) };
const current = () => (VIEWS[location.hash.slice(1)] ? location.hash.slice(1) : "home");

function draw() {
  const name = current(), main = document.getElementById("main");
  document.getElementById("title").textContent = TITLES[name];
  for (const a of document.querySelectorAll(".tabs a")) {
    if (a.getAttribute("href") === "#" + (name === "slow" ? "home" : name)) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  }
  if (!data) return;
  try {
    main.replaceChildren(...VIEWS[name](Date.now()).filter(Boolean));
  } catch (e) {
    main.replaceChildren(el("div.alert.bad", { role: "alert" }, el("b", null, "This screen couldn't be drawn"), el("p", null, "The bot's records are safe on GitHub. ", link("", "Open the project"))));
    console.error(e);
  }
}

async function fetchRecords(newest) {
  const stamp = Math.floor(Date.now() / 60e3);
  const sources = PROJECT ? [
    [`https://raw.githubusercontent.com/${owner}/${repo}/main/${FILE}?t=${stamp}`, {}],
    [`https://api.github.com/repos/${owner}/${repo}/contents/${FILE}?ref=main`, { headers: { Accept: "application/vnd.github.raw+json" } }],
  ] : [[`../${FILE}`, {}]];
  if (newest) sources.reverse();        // right after an order: the first address can lag a little
  let wrong;
  for (const [url, options] of sources) {
    const stop = new AbortController(), timer = setTimeout(() => stop.abort(), 12e3);
    try {
      const r = await fetch(url, { cache: "no-store", credentials: "omit", signal: stop.signal, ...options });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const d = await r.json();
      if (!d.account || !d.runs || !d.tests) throw new Error("the file is not complete");
      return d;
    } catch (e) { wrong = e; } finally { clearTimeout(timer); }
  }
  throw wrong;
}

async function load(newest) {
  if (busy) return;
  busy = true;
  const button = document.getElementById("refresh");
  button.classList.add("busy");
  try {
    const d = await fetchRecords(newest);
    if (!data || !(d.made < data.made)) data = d;
    offline = false;
    loadedAt = Date.now();
    try { localStorage.setItem(SAVED, JSON.stringify(data)); } catch (e) { /* private browsing */ }
  } catch (e) {
    if (!data) { try { data = JSON.parse(localStorage.getItem(SAVED)); } catch (x) { data = null; } }
    offline = Boolean(data);
    if (!data) document.getElementById("main").replaceChildren(el("div.alert.bad", { role: "alert" }, el("b", null, "Couldn't get the bot's records"),
      el("p", null, "Check your connection, then tap the round arrow at the top.")));
  }
  busy = false;
  button.classList.remove("busy");
  draw();
}

window.addEventListener("hashchange", () => { draw(); window.scrollTo(0, 0); Control.refreshPrices(); });
document.getElementById("refresh").addEventListener("click", () => { load(); Control.wake(); });
document.addEventListener("visibilitychange", () => { if (!document.hidden) { if (Date.now() - loadedAt > 5 * 60e3) load(); else if (!Control.typing()) draw(); Control.wake(); } });
draw();
load().then(Control.wake);
