// Run by tests/test_chart.py. Reads candles and settings, writes what the page's own code does with them.
"use strict";
const E = require("../docs/engine.js");
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const candles = input.candles.map(([t, o, h, l, c, v]) => ({ t, o, h, l, c, v }));
const out = { trades: {}, open: {}, peeks: [], levels: 0, wrongLevels: [] };

for (const [name, p] of Object.entries(input.rules)) {
  const whole = E.follow(name, p, candles, null, input.costs);
  out.trades[name] = whole.trades;
  out.open[name] = whole.open;
  // Replay: at many moments, what the page shows must match the full run up to that moment.
  for (let i = E.WARMUP + 7; i < candles.length; i += 61) {
    const moment = candles[i].t + E.STEP;
    const known = E.knownAt(candles, candles, E.STEP, moment);
    if (known.closed.length !== i + 1 || known.running) out.peeks.push([name, i, "saw the wrong candles"]);
    const then = E.follow(name, p, known.closed, known.running, input.costs);
    const same = whole.trades.filter((t) => t.exit_t <= candles[i].t);
    if (JSON.stringify(then.trades) !== JSON.stringify(same)) out.peeks.push([name, i, "different trades"]);
    // The shown leaving price: just past it the rule leaves, just short of it the rule stays.
    if (then.level && i + 1 < candles.length) {
      const get = (c) => { const list = [...known.closed, { ...candles[i + 1], c, h: Math.max(candles[i + 1].h, c), l: Math.min(candles[i + 1].l, c) }]; return E.RULES[name].leave(E.view(list, E.indicators(list), i + 1), p); };
      const nudge = then.level.side === "below" ? -1e-6 : 1e-6;
      out.levels += 1;
      if (!get(then.level.price * (1 + nudge)) || get(then.level.price * (1 - nudge))) out.wrongLevels.push([name, i]);
    }
  }
}

// A running 4-hour candle is built only from smaller ones that had closed.
const Q = 900e3, small = Array.from({ length: 32 }, (_, i) => ({ t: i * Q, o: 100 + i, h: 101 + i, l: 99 + i, c: 100.5 + i, v: 1 }));
out.partial = E.knownAt([{ t: 0, o: 1, h: 1, l: 1, c: 1, v: 1 }, { t: E.STEP, o: 1, h: 1, l: 1, c: 1, v: 1 }], small, Q, E.STEP + 3 * Q);

// The practice account, by hand: no costs first, then the same trade with costs.
const none = { fee: 0, slippage: 0 }, runs = {};
const play = (side, stop, target, bars, costs) => {
  const book = E.newBook(), a = E.ticket(book, { market: "BTC", side, usd: 100, stop, target, t: 0 }, 100, costs);
  book.open.push(a.trade);
  for (const [o, h, l, c] of bars) if (book.open.length) E.settle(book, a.trade, { t: 1, o, h, l, c }, costs);
  return { lose: a.lose, make: a.make, balance: E.balance(book), reason: book.closed.map((t) => t.reason) };
};
runs.buyTarget = play("buy", 90, 120, [[100, 121, 99, 120]], none);
runs.buyBoth = play("buy", 90, 120, [[100, 125, 89, 100]], none);
runs.buyGap = play("buy", 90, 120, [[80, 81, 79, 80]], none);
runs.sellTarget = play("sell", 110, 80, [[100, 101, 79, 80]], none);
runs.sellStop = play("sell", 110, 80, [[100, 111, 99, 100]], none);
runs.costly = play("buy", 90, 120, [[100, 121, 99, 120]], { fee: 0.001, slippage: 0.001 });
out.practice = runs;
const book = E.newBook(), ask = (o) => E.ticket(book, { market: "BTC", side: "buy", usd: 100, stop: 90, target: null, t: 0, ...o }, 100, none).problem || null;
out.refused = { fine: ask({}), big: ask({ usd: 1001 }), small: ask({ usd: 5 }), nan: ask({ usd: NaN }), wrongStop: ask({ stop: 105 }), noStop: ask({ stop: NaN }), wrongTarget: ask({ target: 95 }), sellStop: ask({ side: "sell", stop: 95 }) };
console.log(JSON.stringify(out));
