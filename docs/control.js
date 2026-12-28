// The controls for the bot's own paper trades, on the Trades page. This page can't change
// anything itself: it writes the order as a new issue on GitHub, and the owner submits it there.
// The bot carries it out only if the owner's own GitHub account sent it. See bot/orders.py.
"use strict";

const Control = (() => {
  const KEPT = "paper-bot-orders", WAITS = [4, 8, 12, 20, 30, 30, 45, 60, 60, 90, 120, 120, 180, 180];     // seconds between looks
  const LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  let sent = read(), panel = null, quotes = {}, asking = false, timer = null, looks = 0, trouble = false;

  function read() { try { const x = JSON.parse(localStorage.getItem(KEPT)); return Array.isArray(x) ? x : []; } catch (e) { return []; } }
  function keep() { try { localStorage.setItem(KEPT, JSON.stringify(sent)); } catch (e) { /* private browsing */ } }
  const code = () => Array.from(crypto.getRandomValues(new Uint8Array(6)), (x) => LETTERS[x % LETTERS.length]).join("");
  const button = (cls, text, act, attrs) => { const b = el("button." + cls, { type: "button", ...attrs }, text); b.addEventListener("click", act); return b; };
  const id = (t) => `${t.coin} ${t.rule} ${t.id}`;
  const costs = () => data.chart.costs;
  const price = (t) => (quotes[t.coin] && Date.now() - quotes[t.coin].at < 90e3 ? quotes[t.coin].p : null);
  // What selling the whole trade at x would bring in, after the usual costs, less what was paid.
  const ends = (t, x) => t.qty * x * (1 - costs().slippage) * (1 - costs().fee) - t.paid;
  const outcome = (x) => (tone(x) ? `${x > 0 ? "a gain" : "a loss"} of about ${money(Math.abs(x))}` : "about no gain or loss");

  // ---------------------------------------------------------------- the order itself
  function address(words, plain, tag) {
    const body = `${plain}\n\nThis is an order for my paper-trading bot. No real money.\n\nTap the green button to send it. Please leave the title as it is, because the bot reads it.`;
    return `${PROJECT}/issues/new?title=${encodeURIComponent(`Bot order ${tag}: ${words}`)}&body=${encodeURIComponent(body)}`;
  }
  // The link that opens GitHub. The order is remembered here so the page can say what became of it.
  function go(words, plain, cls, text) {
    const tag = code(), a = el("a.go" + (cls ? "." + cls : ""), { href: address(words, plain, tag), target: "_blank", rel: "noopener" }, text);
    a.addEventListener("click", () => setTimeout(() => {
      sent = [...sent.filter((o) => o.state !== "done").slice(-4), { tag, words, plain, at: Date.now(), state: "new" }];
      panel = null; keep(); follow(); draw(); window.scrollTo(0, 0);
    }, 0));
    return a;
  }
  const how = () => el("p.soft.small", null, "GitHub opens with the order written out. Tap the green button there, then come back.");
  const cancel = () => button("plain", "Cancel", () => { panel = null; draw(); });
  const toggle = (key, extra) => { panel = panel && panel.key === key ? null : { key, ...extra }; draw(); };

  // ---------------------------------------------------------------- what became of an order
  const record = (o) => data.account.orders && data.account.orders.find((x) => x.code === o.tag);
  const unsettled = () => sent.filter((o) => !record(o));
  function follow() { looks = 0; clearTimeout(timer); if (unsettled().length) timer = setTimeout(look, 1000 * WAITS[0]); }
  async function look() {
    clearTimeout(timer);
    if (!data || !PROJECT || document.hidden || !unsettled().length) return;
    const stop = new AbortController(), limit = setTimeout(() => stop.abort(), 12e3);
    try {
      const r = await fetch(`https://api.github.com/repos/${owner}/${repo}/issues?state=all&creator=${owner}&per_page=20`, { cache: "no-store", credentials: "omit", signal: stop.signal });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const found = await r.json();
      let closed = false;
      for (const o of unsettled()) {
        const x = found.find((i) => i.title.startsWith(`Bot order ${o.tag}:`));
        if (x) { o.state = x.state === "closed" ? "answered" : "waiting"; closed = closed || x.state === "closed"; }
      }
      trouble = false;
      keep();
      if (closed) await load(true);
    } catch (e) { trouble = true; } finally { clearTimeout(limit); }
    if (unsettled().length && looks < WAITS.length - 1) { looks += 1; timer = setTimeout(look, 1000 * WAITS[looks]); }
    draw();
  }
  const forget = (o) => { sent = sent.filter((x) => x !== o); keep(); draw(); };
  function news() {
    return sent.slice().reverse().map((o) => {
      const r = record(o), box = (cls, head, ...rest) => el("div.alert.order" + cls, { role: "status" }, el("b", null, head), ...rest);
      if (r) return box(r.result === "done" ? ".good" : ".bad", r.result === "done" ? "Done" : "Not done", el("p", null, r.text), button("plain", "OK", () => forget(o)));
      if (o.state === "waiting" || o.state === "answered") return box("", "Your order is waiting", el("p", null, o.plain),
        el("p.soft", null, Date.now() - o.at > 15 * 60e3 ? "This is taking longer than usual. The bot tries again at its next check, about every 4 hours." : "GitHub has it, and the bot is on it. This page keeps looking for the answer."),
        button("plain", "Look again", () => { looks = 0; look(); }));
      return box("", "Did you send it on GitHub?", el("p", null, o.plain),
        el("p.soft", null, trouble ? "I couldn't check with GitHub just now." : "GitHub doesn't show this order yet. It is sent only once you tap the green button there."),
        el("p.row", null, el("a", { href: address(o.words, o.plain, o.tag), target: "_blank", rel: "noopener" }, "Open it again"), button("plain", "Look again", () => { looks = 0; look(); }), button("plain", "Drop it", () => forget(o))));
    });
  }

  // ---------------------------------------------------------------- one trade
  const amount = (n) => { const s = n.value.trim().replace(/[,$\s]/g, ""); return s === "" ? null : /^\d{1,7}(\.\d{1,2})?$/.test(s) ? Number(s) : NaN; };
  function closePanel(t) {
    const p = price(t) || t.price, name = coin(t.coin);
    return el("div.panel", null, el("p", null, el("b", null, `Sell this ${name} trade now?`)),
      el("p.small", null, `At ${money(p)} it would end with ${outcome(ends(t, p))}, after costs. The bot sells at the price when your order arrives, often a minute or so later.`),
      el("p.small", null, `${title(t.rule)} won't buy ${name} straight back. It waits for a new signal.`),
      how(), go(`close ${id(t)}`, `Sell the ${name} trade of ${title(t.rule)} now.`, "sell", "Yes, open GitHub to sell"), cancel());
  }
  function pricesPanel(t) {
    const now = price(t) || t.price, name = coin(t.coin);
    const field = (text, key, attrs) => {
      const n = el("input", { type: "text", inputmode: "decimal", autocomplete: "off", ...attrs });
      n.value = panel[key];
      n.addEventListener("input", () => { panel[key] = n.value; check(); });
      return [n, el("label", null, text, n)];
    };
    const [stop, a] = field("Sell if it falls to", "stop"), [target, b] = field("Sell if it rises to", "target", { placeholder: "No target" });
    const say = el("p.small"), send = el("div"), was = { stop: Number(t.stop.toFixed(2)), target: t.target ? Number(t.target.toFixed(2)) : null };
    function check() {
      const s = amount(stop), g = amount(target), live = price(t) || now;
      const wrong = s === null || Number.isNaN(s) ? "Type a price to sell at if it falls." : Number.isNaN(g) || g === 0 ? "Type the target as a plain price, or leave it empty."
        : s < was.stop ? `The first price can only move up from ${money(was.stop)}, so your loss can't grow.` : s >= live ? `The first price must be below the price now, ${money(live)}.`
          : g !== null && g <= live ? `The target must be above the price now, ${money(live)}.` : s === was.stop && g === was.target ? "Change a price to go on." : null;
      say.className = "small " + (wrong ? "soft" : "");
      if (wrong) { say.textContent = wrong; send.replaceChildren(); return; }
      say.textContent = `If it falls to ${money(s)}: ${outcome(ends(t, s))}.` + (g === null ? " No target, so a rise doesn't sell it by itself." : ` If it rises to ${money(g)}: ${outcome(ends(t, g))}.`);
      const words = `sell ${id(t)} stop ${s === was.stop ? "keep" : s.toFixed(2)} target ${g === was.target ? "keep" : g === null ? "none" : g.toFixed(2)}`;
      const plain = `Sell the ${name} trade of ${title(t.rule)} if it falls to ${money(s)}` + (g === null ? ". No target." : ` or rises to ${money(g)}.`);
      send.replaceChildren(how(), go(words, plain, "", "Open GitHub to set this"));
    }
    check();
    return el("div.panel", null, el("p", null, el("b", null, `When should the bot sell this ${name}?`)), el("p.small.soft", null, `Price now: ${money(now)}. You paid ${money(t.entry)}. The rule can still sell it earlier.`),
      el("div.fields.two", null, a, b), say, send, cancel());
  }
  function trade(t, now) {
    const live = t.paid ? price(t) : null, pnl = live ? t.qty * live - t.paid : t.pnl, key = id(t), mode = panel && panel.trade === key ? panel.mode : null;
    const line = (text) => el("div.soft.small", null, text);
    const controls = PROJECT && t.id && t.paid ? [
      el("div.pair", null,
        button("tool", "Close now", () => toggle("close " + key, { trade: key, mode: "close" }), { "aria-expanded": String(mode === "close") }),
        button("tool", "Set sell prices", () => toggle("sell " + key, { trade: key, mode: "sell", stop: t.stop.toFixed(2), target: t.target ? t.target.toFixed(2) : "" }), { "aria-expanded": String(mode === "sell") })),
      mode === "close" ? closePanel(t) : mode === "sell" ? pricesPanel(t) : null] : [];
    return el("div", null, el("div.between", null, el("h3", null, `${coin(t.coin)}, ${title(t.rule)}`), el("b.num" + (tone(pnl) ? "." + tone(pnl) : ""), null, gain(pnl))),
      line(`Bought at ${money(t.entry)}, ${moment(time(t.opened), now)}`), line(live ? `Now at ${money(live)}` : `Last seen at ${money(t.price)}`),
      line(`Sells if it falls to ${money(t.stop)}${t.target ? ` or rises to ${money(t.target)}` : ""}${t.changed ? ", set by you" : ""}`),
      onTrial(t.rule) ? line("Paper trial: this rule failed its tests") : null, ...controls);
  }

  // ---------------------------------------------------------------- the whole bot
  function bot() {
    const a = data.account, n = a.open.length;
    if (!PROJECT || a.paused === undefined) return null;
    const state = a.stopped ? ["Stopped", ".bad"] : a.paused ? ["Buying paused", ".warn"] : ["Trading by itself", ""];
    const ask = (key, text) => button("tool", text, () => toggle(key), { "aria-expanded": String(Boolean(panel && panel.key === key)) });
    const open = (head, text, link) => el("div.panel", null, el("p", null, el("b", null, head)), el("p.small", null, text), how(), link, cancel());
    const panels = {
      pause: () => open("Pause buying?", "The bot opens no new trades until you allow it again. Open trades carry on and still sell by themselves.", go("pause", "Pause buying. Open trades carry on.", "", "Open GitHub to pause")),
      unpause: () => open("Let the bot buy again?", "It can buy at its next check, when a rule gives a signal.", go("unpause", "Let the bot buy again.", "", "Open GitHub to go on")),
      stop: () => open("Sell everything and stop?", `${n ? `This sells ${n === 1 ? "the open trade" : n === 2 ? "both open trades" : `all ${n} open trades`} at the price now, ending with ${outcome(a.open.reduce((x, t) => x + ends(t, price(t) || t.price), 0))} on ${n === 1 ? "it" : "them"}.` : "Nothing is open right now."} No new trades until you resume.`, go("stop", "Sell every trade and stop the bot.", "sell", "Yes, open GitHub to stop")),
      resume: () => open("Start the bot again?", a.stopped_by_you ? "It can buy again at its next check, even the same coins." : "The bot stopped itself after a big fall in the account. If you go on, it measures the next fall from here.", go("resume", "Start the bot again.", "", "Open GitHub to resume")),
    };
    return el("section.card.control", null, el("div.between", null, el("h3", null, "The bot"), el("span.tag" + state[1], null, state[0])),
      el("p.soft.small", null, a.stopped ? "Every trade is sold and nothing new opens." : a.paused ? `Paused ${moment(time(a.paused), Date.now())}. Open trades still sell by themselves.` : "It checks about every 4 hours, and buys and sells on its own."),
      data.slow ? el("p.soft.small", null, "These buttons don't touch the ", el("a", { href: "#slow" }, "slow Bitcoin rule"), ". It has its own pretend money and carries on.") : null,
      a.stopped ? el("div.pair", null, ask("resume", "Resume")) : el("div.pair", null, a.paused ? ask("unpause", "Allow buying") : ask("pause", "Pause buying"), ask("stop", "Stop everything")),
      panel && panels[panel.key] ? panels[panel.key]() : null);
  }
  const waitsFor = () => (data.account.sat_out || []).map(([r, c]) => el("p.soft.small", null, `${title(r)} waits for a new signal before it buys ${coin(c)} again, because of your sale.`));
  function past(now) {
    const list = data.account.orders || [];
    if (!list.length) return null;
    const names = { close: "Close", sell: "Sell prices", pause: "Pause buying", unpause: "Allow buying", stop: "Stop everything", resume: "Resume", unknown: "Unknown order" };
    return el("details.card.more", null, el("summary", null, "Your orders", chevron()), el("div", null, list.map((o) => el("div.past", null,
      el("div.between", null, el("b", null, names[o.what] + (o.coin ? `, ${coin(o.coin)}` : "")), el("span.small", null, o.result === "done" ? "Done" : "Not done")),
      el("div.soft.small", null, moment(time(o.answered), now)), el("div.small", null, o.text)))));
  }

  // ---------------------------------------------------------------- live prices
  const typing = () => { const n = document.activeElement; return Boolean(n && n.tagName === "INPUT" && document.getElementById("main").contains(n)); };
  async function refreshPrices() {
    if (asking || !data || document.hidden || current() !== "trades") return;
    const coins = [...new Set(data.account.open.map((t) => t.coin))].filter((c) => !quotes[c] || Date.now() - quotes[c].at > 25e3);
    if (!coins.length) return;
    asking = true;
    const got = await Promise.all(coins.map((c) => Chart.quote(c).then((p) => { quotes[c] = { p, at: Date.now() }; return true; }, () => false)));
    asking = false;
    if (got.includes(true) && !typing() && current() === "trades") draw();
  }
  setInterval(refreshPrices, 30e3);
  function wake() { refreshPrices(); if (unsettled().length) { looks = 0; look(); } }

  return { news, trade, bot, past, waitsFor, wake, refreshPrices, typing };
})();
