// The slow Bitcoin rule beside just holding Bitcoin. It only shows what bot/slow.py recorded.
"use strict";

const Slow = (() => {
  const day = (s) => date(time(s.length > 10 ? s : s + " 00:00"));
  const kept = () => (data.slow && data.slow.now ? data.slow : null);
  const inBitcoin = (s) => s.quarters.filter((q) => q.in_btc).length;
  const holds = (s) => { const n = inBitcoin(s); return n === 0 ? "All in cash" : n === s.quarters.length ? "All in Bitcoin" : `${n} of ${s.quarters.length} parts in Bitcoin`; };
  const gap = (x) => { const d = x.rule - x.hold; return !tone(d) ? "They are level." : `The rule is ${money(Math.abs(d))} ${d > 0 ? "ahead of" : "behind"} just holding.`; };
  const against = (x) => `Bitcoin closed at ${money(x.close)}, ${x.above ? "above" : "below"} its 200-day average of ${money(x.average)}`;
  const starts = () => `Both begin with a pretend $1,000. Start: ${moment(time(data.slow.start), Date.now())}.`;
  const pair = (s) => el("dl.facts.two", null,
    el("div", null, el("dt", null, el("span.key.rule", { "aria-hidden": "true" }), "The rule"), el("dd.num", null, money(s.now.rule))),
    el("div", null, el("dt", null, el("span.key.hold", { "aria-hidden": "true" }), "Just holding Bitcoin"), el("dd.num", null, money(s.now.hold))));
  const tag = () => el("span.tag.warn", null, "Not proven");
  function trouble(s) {
    const box = (head, text) => el("div.alert.bad", { role: "status" }, el("b", null, head), el("p", null, text));
    return [s.broken ? box("These figures couldn't be read", "The bot's file for this rule can't be opened. The bot's own trades aren't affected.") : null,
      s.problem ? box("The last check had to wait", `${s.problem.charAt(0).toUpperCase() + s.problem.slice(1)}. It tries again at the next check, and no week is lost.`) : null,
      s.checked && Date.now() - time(s.checked) > 48 * HOUR ? box("These figures are old", `They were last checked ${moment(time(s.checked), Date.now())}. No week is lost: the next check works through the days it missed.`) : null,
      s.code_changed ? box("The rule's program changed after it began", "Its answer can't be trusted as it stands.") : null];
  }

  function card() {
    if (!data.slow) return [];
    const s = kept();
    return [el("h2", null, "Slow Bitcoin rule"), el("a.card.rowlink", { href: "#slow" },
      el("div.between", null, el("h3", null, s ? holds(s) : data.slow.start ? "Not started yet" : "No figures"), tag()),
      s ? pair(s) : el("p.soft.small", null, data.slow.start ? starts() : "Its figures couldn't be read just now."),
      s ? el("div.between.more-row", null, el("span.soft.small", null, "Why, and when it can change"), chevron()) : null)];
  }

  function lines(s) {
    const now = [s.now.time, s.now.rule, s.now.hold], old = s.history.filter((p) => time(p[0]) < time(now[0]));
    const points = [...old, now].map(([t, r, h]) => [time(t), r, h]);
    if (points.length < 2) return el("p.soft.small", null, "A line for each $1,000 appears here after the next check.");
    const W = 340, H = 150, top = 10, bottom = 140, right = W - 52, all = points.flatMap((p) => [p[1], p[2]]);
    const mid = (Math.min(...all) + Math.max(...all)) / 2, half = Math.max((Math.max(...all) - Math.min(...all)) / 2 * 1.15, s.money * 0.01);
    const x = (t) => 4 + (right - 8) * (t - points[0][0]) / (points[points.length - 1][0] - points[0][0]), y = (v) => bottom - (bottom - top) * (v - mid + half) / (2 * half);
    const c = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `The rule is at ${money(now[1])} and just holding Bitcoin at ${money(now[2])}` });
    for (const v of [mid + half, mid, mid - half]) {
      const label = svg("text", { x: right + 6, y: y(v) + 4 });
      label.textContent = "$" + Math.round(v).toLocaleString("en-US");
      c.append(svg("line", { class: "grid", x1: 0, x2: right, y1: y(v), y2: y(v) }), label);
    }
    for (const [i, cls] of [[2, "path hold"], [1, "path"]]) c.append(svg("path", { class: cls, d: points.map((p, n) => (n ? "L" : "M") + x(p[0]).toFixed(1) + " " + y(p[i]).toFixed(1)).join("") }));
    const cross = svg("line", { class: "cross", y1: 4, y2: bottom + 4, visibility: "hidden" }), dots = [svg("circle", { class: "end hold", r: 4 }), svg("circle", { class: "end", r: 5 })];
    c.append(cross, ...dots);
    const heading = el("p.soft.small.num");
    const show = (p, touched) => {
      dots.forEach((d, i) => { d.setAttribute("cx", x(p[0])); d.setAttribute("cy", y(p[2 - i])); });
      cross.setAttribute("x1", x(p[0])); cross.setAttribute("x2", x(p[0])); cross.setAttribute("visibility", touched ? "visible" : "hidden");
      heading.textContent = touched ? `${date(p[0])}: rule ${money(p[1])}, holding ${money(p[2])}` : "What each pretend $1,000 is worth";
    };
    const end = () => show(points[points.length - 1], false);
    c.addEventListener("pointermove", (e) => {
      const box = c.getBoundingClientRect(), at = (e.clientX - box.left) * W / box.width;
      show(points.reduce((a, b) => (Math.abs(x(b[0]) - at) < Math.abs(x(a[0]) - at) ? b : a)), true);
    });
    for (const e of ["pointerleave", "pointerup", "pointercancel"]) c.addEventListener(e, end);
    end();
    return el("figure.card.chart", null, heading, c, el("div.dates", { "aria-hidden": "true" }, el("span", null, date(points[0][0])), el("span", null, "Now")));
  }

  function view(now) {
    const s = data.slow;
    if (!s) return [el("div.card.empty", null, el("h3", null, "Nothing here yet"), el("p", null, "The slow Bitcoin rule has not been set up."))];
    const back = el("p", null, el("a", { href: "#home" }, "Back to Home"));
    if (!s.now) return [back, ...trouble(s), s.start ? el("div.card.empty", null, el("h3", null, "Not started yet"), el("p", null, starts())) : null];
    const n = inBitcoin(s), all = s.quarters.length, last = s.done[s.done.length - 1], answer = s.done.find((x) => x.answer);
    const part = s.choice.quarters.length === all ? "all four parts" : `part ${s.choice.quarters[0]}`, up = s.quarters.findIndex((q) => q.next === s.next) + 1;
    const flips = s.latest.above !== s.quarters[up - 1].in_btc;
    return [back, ...trouble(s),
      el("p.soft", null, "It holds Bitcoin while the price is above its average of the last 200 days, and pretend cash while it's below. The test is whether that beats buying Bitcoin once and leaving it."),
      el("section.card", null, el("div.between", null, el("h3", null, holds(s)), tag()), pair(s), el("p.gap", null, el("b", null, gap(s.now))), el("p.soft.small", null, `Checked ${moment(time(s.checked), now)}. Selling costs come off only when it sells.`)),
      lines(s),
      el("section.card", null, el("h3", null, "Why"),
        el("p", null, `On ${day(s.choice.day)}, ${against(s.choice)}. So ${part} ${s.choice.quarters.length === 1 ? "is" : "are"} in ${s.choice.above ? "Bitcoin" : "cash"}.`),
        n > 0 && n < all ? el("p.soft.small", null, "The parts can differ, because each one was chosen in a different week.") : null,
        el("h3", null, "When it can change"),
        el("p", null, `Next on ${date(time(s.next))}, and only for part ${up}, a quarter of the money. It goes by the closing price of the day before.`),
        el("p.soft.small", null, `${s.latest.day === s.choice.day ? "" : `At the latest daily close, ${day(s.latest.day)}, ${against(s.latest)}. `}If it ${s.latest.day === s.choice.day ? "stays" : "stayed"} like that, part ${up} ${s.latest.day === s.choice.day ? "will" : "would"} ${flips ? (s.latest.above ? "buy Bitcoin" : "sell its Bitcoin") : s.latest.above ? "stay in Bitcoin" : "stay in cash"}.`)),
      answer ? el("section.card", null, el("h3", null, answer.answer === "YES" ? "It beat just holding" : "It didn't beat just holding"), el("p", null, `Judged on ${date(time(answer.date + " 00:00"), true)}: the rule ${money(answer.rule)}, just holding ${money(answer.hold)}, as if both had been sold. One stretch of three years isn't a promise.`)) : null,
      el("details.card.more", null, el("summary", null, "The four parts", chevron()), el("div", null, s.quarters.map((q, i) => el("div.past", null,
        el("div.between", null, el("b", null, `Part ${i + 1}: ${q.in_btc ? "Bitcoin" : "cash"}`), el("span.soft.small", null, `Next choice ${date(time(q.next))}`)))))),
      s.trades.length ? el("details.card.more", null, el("summary", null, "Its buys and sells", chevron()), el("div", null, s.trades.map((t) => el("div.past", null,
        el("div.between", null, el("b", null, `${t.side === "BUY" ? "Bought" : "Sold"}, part ${t.quarter}`), el("span.num", null, money(t.usd))), el("div.soft.small", null, `${date(time(t.time), true)} at ${money(t.price)}, cost ${money(t.cost)}`))))) : null,
      el("details.card.more", null, el("summary", null, "How it is judged", chevron()), el("dl", null,
        el("dt", null, "Once a year"), el("dd", null, `On ${s.looks.map((x) => date(time(x), true)).join(", ")}. The first two only show who is ahead. The last one is the answer.`),
        el("dt", null, "It beat holding if"), el("dd", null, "on the last date it has more money than just holding, more than the $1,000 it began with, and was ahead on at least two of the three dates. Anything else is a no."),
        ...s.done.flatMap((x) => [el("dt", null, date(time(x.date + " 00:00"), true)), el("dd", null, `Rule ${money(x.rule)}, just holding ${money(x.hold)}: ${x.ahead ? "ahead" : "behind"}`)]),
        el("dt", null, "Costs"), el("dd", null, `${(100 * s.cost_each_way).toFixed(2)}% on every buy and sell, for both. So far the rule paid ${money(s.costs)} and just holding ${money(s.hold_cost)}.`),
        el("dt", null, "The buttons under Trades"), el("dd", null, "Pause buying and Stop everything are for the bot's own $1,000. They don't touch this rule."))),
      el("p.closing", null, "Pretend money only. On past prices this rule lost less in the 2022 fall and missed much of the big rises. It hasn't passed a test. ", PROJECT ? link("/blob/main/reports/slow-plan.md", "Read the full terms") : null)];
  }
  return { card, view };
})();
