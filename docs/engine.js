// The sums behind the chart page: the bot's rules, followed candle by candle, and the
// practice account. No page, no internet. tests/test_chart.py checks that the rules here
// make the same trades as the bot's own Python.
"use strict";

const Engine = (() => {
  const STEP = 4 * 3600e3;       // the rules only ever work on 4-hour candles
  const WARMUP = 200;            // candles a rule needs before it may act, as in backtest/view.py

  // ---------------------------------------------------------------- what a rule may see
  function indicators(candles) {
    const memo = {};
    const mean = (xs, n) => {
      const out = [];
      let total = 0;
      xs.forEach((x, i) => { total += x; if (i >= n) total -= xs[i - n]; out.push(total / Math.min(i + 1, n)); });
      return out;
    };
    const edge = (key, pick, n) => candles.map((_, i) => {
      let best = candles[Math.max(0, i - n + 1)][key];
      for (let j = Math.max(0, i - n + 1); j <= i; j++) best = pick(best, candles[j][key]);
      return best;
    });
    const make = {
      sma: (n) => mean(candles.map((c) => c.c), n),
      avgVolume: (n) => mean(candles.map((c) => c.v), n),
      ema: (n) => { const k = 2 / (n + 1), out = []; candles.forEach((c, i) => out.push(i ? out[i - 1] + k * (c.c - out[i - 1]) : c.c)); return out; },
      atr: (n) => {
        const out = [];
        candles.forEach((c, i) => {
          const prev = i ? candles[i - 1].c : null;
          const range = i ? Math.max(c.h - c.l, Math.abs(c.h - prev), Math.abs(c.l - prev)) : c.h - c.l;
          out.push(i ? out[i - 1] + (range - out[i - 1]) / n : range);
        });
        return out;
      },
      rsi: (n) => {
        let up = 0, down = 0;
        return candles.map((c, i) => {
          const move = i ? c.c - candles[i - 1].c : 0;
          up += (Math.max(move, 0) - up) / n;
          down += (Math.max(-move, 0) - down) / n;
          return up + down === 0 ? 50 : 100 * up / (up + down);
        });
      },
      highest: (n) => edge("h", Math.max, n),
      lowest: (n) => edge("l", Math.min, n),
    };
    return (name, n) => memo[name + n] || (memo[name + n] = make[name](n));
  }

  // Everything counts back from candle i. There is no way to ask for a later one.
  function view(candles, get, i) {
    const at = (ago) => { if (!(ago >= 0) || ago > i) throw new Error("a rule cannot look there"); return i - ago; };
    const v = {};
    for (const [name, key] of [["close", "c"], ["high", "h"], ["low", "l"], ["volume", "v"]]) v[name] = (ago = 0) => candles[at(ago)][key];
    for (const name of ["sma", "ema", "rsi", "atr", "highest", "lowest", "avgVolume"]) v[name] = (n, ago = 0) => get(name, n)[at(ago)];
    return v;
  }

  // ---------------------------------------------------------------- the rules, as in strategies/
  // level: the close at which the rule would leave next, where that is one clear price.
  const below = (v, p) => v.close() - p.stop_atr * v.atr(14);
  const RULES = {
    breakout: {
      enter: (v, p) => (v.close() > v.highest(p.high_of, 1) && v.volume() > p.busy * v.avgVolume(20, 1) ? below(v, p) : null),
      leave: (v, p) => v.close() < v.lowest(Math.floor(p.high_of / 2), 1),
      level: (v, p) => ({ side: "below", price: v.lowest(Math.floor(p.high_of / 2)) }),
    },
    month_trend: {
      enter: (v, p) => (v.close() > v.close(p.candles_back) && v.close() > v.ema(20) ? below(v, p) : null),
      leave: (v, p) => v.close() < v.close(p.candles_back),
      level: (v, p) => ({ side: "below", price: v.close(p.candles_back - 1) }),
    },
    surge: {
      enter: (v, p) => {
        const busy = v.volume() > p.times_usual * v.avgVolume(42, 1);
        const strong = v.close() > v.close(1) && v.close() >= v.low() + 0.75 * (v.high() - v.low());
        return busy && strong && v.close() > v.ema(50) ? below(v, p) : null;
      },
      leave: (v) => v.close() < v.ema(50),
      level: (v) => ({ side: "below", price: v.ema(50) }),
    },
    trend: {
      targetR: 3,
      enter: (v, p) => (v.ema(p.fast) > v.ema(p.slow) && v.ema(p.fast, 1) <= v.ema(p.slow, 1) && v.volume() > p.busy * v.avgVolume(20, 1) ? below(v, p) : null),
      leave: (v, p) => v.ema(p.fast) < v.ema(p.slow),
    },
    bounce: {
      enter: (v, p) => (v.rsi(14) < p.rsi_below && v.close() < v.sma(20) ? below(v, p) : null),
      leave: (v) => v.close() >= v.sma(20),
      level: (v) => ({ side: "above", price: v.sma(19) }),
    },
    dip: {
      enter: (v, p) => (v.ema(50) > v.sma(200) && v.rsi(4) < p.rsi_below ? below(v, p) : null),
      leave: (v) => v.rsi(4) > 60,
    },
    panic: {
      enter: (v, p) => {
        const fell = v.close(1) - v.close() > p.fall_atr * v.atr(14, 1);
        return fell && v.volume() > 2 * v.avgVolume(42, 1) && v.close() < v.ema(20) ? below(v, p) : null;
      },
      leave: (v) => v.close() >= v.ema(20),
      level: (v) => ({ side: "above", price: v.ema(20) }),
    },
  };

  // ---------------------------------------------------------------- following one rule
  // closed: finished 4-hour candles, oldest first. running: the unfinished one so far, or null.
  // A decision is made on a finished candle and filled at the next price, never at its own.
  function follow(name, settings, closed, running, costs, until = Infinity) {
    const rule = RULES[name], get = indicators(closed), trades = [];
    let open = null, waiting = null, level = null;
    const sell = (t, price, reason) => {
      const got = price * (1 - costs.slippage);
      const made = got * (1 - costs.fee) - open.entry * (1 + costs.fee);
      trades.push({ ...open, exit_t: t, exit: got, r: made / open.risk, reason });
      open = null;
    };
    const fill = (c) => {
      const order = waiting;
      waiting = null;
      if (!order) return;
      if (order.side === "sell") { sell(c.t, c.o, "rule"); return; }
      const entry = c.o * (1 + costs.slippage), stop = order.stop;
      if (!(stop > 0) || stop >= entry) return;
      open = { entry_t: c.t, entry, stop, target: rule.targetR ? entry + rule.targetR * (entry - stop) : null,
        risk: entry * (1 + costs.fee) - stop * (1 - costs.slippage) * (1 - costs.fee) };
    };
    const check = (c) => {
      if (!open) return;
      if (c.o <= open.stop) sell(c.t, c.o, "stop");
      else if (c.l <= open.stop) sell(c.t, open.stop, "stop");
      else if (open.target && c.h >= open.target) sell(c.t, open.target, "target");
    };
    for (let i = 0; i < closed.length; i++) {
      const c = closed[i];
      if (c.t >= until) {
        if (open) sell(c.t, closed[i - 1].c, "end");
        return { trades, open: null, waiting: null, level: null, ended: true };
      }
      fill(c);
      check(c);
      if (i < WARMUP) continue;
      const v = view(closed, get, i);
      if (open) {
        if (rule.leave(v, settings)) waiting = { side: "sell" };
        level = rule.level ? rule.level(v, settings) : null;
      } else {
        const stop = rule.enter(v, settings);
        if (stop !== null) waiting = { side: "buy", stop };
      }
    }
    if (running && running.t < until) {
      const had = open;
      fill(running);
      check(running);
      if (open !== had) level = null;
    }
    const now = running || closed[closed.length - 1];
    if (open) open = { ...open, r: (now.c * (1 - costs.slippage) * (1 - costs.fee) - open.entry * (1 + costs.fee)) / open.risk };
    return { trades, open, waiting, level: open ? level : null, ended: false };
  }

  // What could be known at a moment: finished 4-hour candles, and the running one built only
  // from smaller candles that had already closed.
  function knownAt(four, bars, size, moment) {
    const closed = four.filter((c) => c.t + STEP <= moment);
    const start = Math.floor(moment / STEP) * STEP;
    const parts = size < STEP ? bars.filter((b) => b.t >= start && b.t + size <= moment) : [];
    const running = parts.length ? { t: start, o: parts[0].o, h: Math.max(...parts.map((b) => b.h)), l: Math.min(...parts.map((b) => b.l)),
      c: parts[parts.length - 1].c, v: parts.reduce((a, b) => a + b.v, 0) } : null;
    return { closed, running };
  }

  // ---------------------------------------------------------------- the practice account
  // Pretend money on this phone only. "buy" gains when the price rises, "sell" when it falls.
  const newBook = () => ({ start: 1000, open: [], closed: [] });
  const balance = (book) => book.start + book.closed.reduce((a, t) => a + t.pnl, 0);
  const free = (book) => balance(book) - book.open.reduce((a, t) => a + t.usd, 0);
  function result(trade, price, costs) {
    const buy = trade.side === "buy", out = price * (1 + (buy ? -1 : 1) * costs.slippage);
    return { out, pnl: trade.qty * ((buy ? out - trade.entry : trade.entry - out) - costs.fee * (out + trade.entry)) };
  }
  function ticket(book, order, price, costs) {
    const { side, usd, stop, target } = order, buy = side === "buy";
    if (book.open.some((t) => t.market === order.market)) return { problem: "You already have a practice trade open here. Close it first." };
    if (!(usd >= 10)) return { problem: "The smallest practice trade is $10." };
    if (usd > free(book) + 1e-9) return { problem: `You have $${Math.max(0, free(book)).toFixed(2)} of practice money free.` };
    const entry = price * (1 + (buy ? 1 : -1) * costs.slippage);
    if (!(stop > 0) || (buy ? stop >= entry || stop >= price : stop <= entry || stop <= price)) return { problem: `The stop has to be ${buy ? "below" : "above"} the price.` };
    if (!buy && stop > 2 * entry) return { problem: "That stop is too far away." };
    if (target !== null && !(target > 0 && (buy ? target > Math.max(entry, price) : target < Math.min(entry, price)))) return { problem: `The target has to be ${buy ? "above" : "below"} the price.` };
    const trade = { market: order.market, side, usd, qty: usd / entry, entry, stop, target, t: order.t };
    return { trade, lose: result(trade, stop, costs).pnl, make: target === null ? null : result(trade, target, costs).pnl };
  }
  function close(book, trade, price, t, reason, costs) {
    const { out, pnl } = result(trade, price, costs);
    book.open = book.open.filter((x) => x !== trade);
    book.closed.push({ ...trade, exit: out, exit_t: t, pnl, reason });
  }
  // Settles one trade against one candle. If both prices were touched, the stop counts.
  function settle(book, trade, bar, costs) {
    const buy = trade.side === "buy", past = (price, level) => (buy ? price <= level : price >= level);
    if (past(bar.o, trade.stop)) close(book, trade, bar.o, bar.t, "stop", costs);
    else if (past(buy ? bar.l : bar.h, trade.stop)) close(book, trade, trade.stop, bar.t, "stop", costs);
    else if (trade.target !== null && (buy ? bar.h >= trade.target : bar.l <= trade.target)) close(book, trade, trade.target, bar.t, "target", costs);
    else return false;
    return true;
  }

  return { STEP, WARMUP, RULES, indicators, view, follow, knownAt, newBook, balance, free, result, ticket, close, settle };
})();
if (typeof module !== "undefined") module.exports = Engine;
