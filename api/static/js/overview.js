// Overview tab (canvas "Soft · Обзор"): the month total, the daily chart, KPIs, categories, banks, top merchants.
import { $, $$, esc } from "./core.js";
import { t } from "./i18n.js";
import { nf0, money, catName, curMonth, dayKey, fmtDate, tint, catIcon, glyph } from "./format.js";
import { st } from "./state.js";
import { api } from "./api.js";
import { route, setBadge } from "./shell.js";
import { load } from "./views.js";

export const overview = () => load(() => api(`/api/summary?month=${st.month}`), (s) => {
  const v = $("#view");
  setBadge(s.unparsed);
  const kgs = s.totals.find((x) => x.currency === "KGS") || { spent: 0, income: 0, transfers_out: 0, n_out: 0 };
  const others = s.totals.filter((x) => x.currency !== "KGS" && Number(x.spent) > 0);

  const [y, m] = st.month.split("-").map(Number);
  const days = new Date(y, m, 0).getDate();
  const byDay = Object.fromEntries(s.daily.map((d) => [Number(d.day.slice(8, 10)), Number(d.total)]));
  const max = Math.max(1, ...Object.values(byDay));
  const todayN = st.month === curMonth() ? Number(dayKey(new Date().toISOString()).slice(8, 10)) : 0;
  const elapsed = todayN || days;
  const bars = Array.from({ length: days }, (_, i) => { const d = i + 1, val = byDay[d] || 0;
    return `<div class="bar ${val ? "" : "empty"}" style="height:${Math.max(2, (val / max) * 100)}%"></div>`; }).join("");
  const catMax = Math.max(1, ...s.by_category.map((c) => Number(c.total)));

  // the chart opens on today, a past month on its biggest day
  const day0 = todayN || Number(Object.keys(byDay).reduce((a, d) => (byDay[d] > (byDay[a] || 0) ? d : a), 1));
  const dayText = (d) => { const amount = money(byDay[d] || 0, "KGS", true);
    return d === todayN ? t("overview.today", { amount }) : t("overview.dayAmount", { day: fmtDate(`${st.month}-${String(d).padStart(2, "0")}`), amount }); };

  v.innerHTML = `
    <section class="spent" aria-labelledby="spent-label">
      <h2 class="label" id="spent-label">${esc(t("overview.spent"))}</h2>
      <p class="value num">${nf0().format(kgs.spent)}<small>${esc(t("currency.KGS.long"))}</small></p>
      ${others.length ? `<p class="other-cur">${esc(t("overview.alsoIn", { list: others.map((o) => money(o.spent, o.currency)).join(" · ") }))}</p>` : ""}
    </section>
    <div class="ov-grid">
      ${s.unparsed ? `<button class="card alert wide" id="go-inbox"><span>${esc(t("overview.unparsed", { n: s.unparsed }))}</span><b>${esc(t("overview.review"))} ›</b></button>` : ""}
      <section class="card wide" aria-label="${esc(t("overview.byDay"))}">
        <div class="chart-head"><span>${esc(t("overview.byDay"))}</span><span class="num" id="day-amount"></span></div>
        <div class="chart" id="chart" role="slider" tabindex="0" aria-label="${esc(t("overview.byDay"))}" aria-valuemin="1" aria-valuemax="${elapsed}">${bars}</div>
        <div class="chart-axis" aria-hidden="true"><span>1</span><span>${Math.ceil(days / 2)}</span><span>${days}</span></div>
      </section>
      <div class="card kpi-card"><p class="k-label">${esc(t("overview.avgDay"))}</p><p class="k-value num">${money(kgs.spent / elapsed, "KGS", true)}</p></div>
      <div class="card kpi-card"><p class="k-label">${esc(t("overview.incomeTitle"))}</p><p class="k-value num in">+${money(kgs.income, "KGS", true)}</p></div>
      ${Number(kgs.transfers_out) ? `<div class="card kpi-card wide"><p class="k-label">${esc(t("overview.transfersTitle"))}</p><p class="k-value num">${money(kgs.transfers_out, "KGS", true)}</p></div>` : ""}
      <div class="card list wide">${s.by_category.length ? s.by_category.map((c) => `
        <button class="item" data-cat="${c.id ?? 0}">
          <span class="ic" aria-hidden="true" style="background:${tint(c.color)}">${catIcon(c.code, c.emoji, c.color)}</span>
          <span class="main"><span class="t-row"><span class="t">${esc(catName(c.name, c.code) || t("category.none"))}</span><b class="num">${money(c.total, "KGS", true)}</b></span>
            <span class="meter"><i style="width:${(c.total / catMax) * 100}%;background:${/^#[0-9a-f]{3,8}$/i.test(c.color || "") ? c.color : "var(--muted)"}"></i></span>
            <span class="s">${esc(t("count.ops", { n: c.n }))} · ${Math.round((c.total / Math.max(1, Number(kgs.spent) + Number(kgs.transfers_out))) * 100)}%</span></span>
        </button>`).join("") : `<p class="empty-state">${esc(t("overview.empty"))}</p>`}</div>
    </div>
    ${s.by_bank.length ? `<h2>${esc(t("overview.banks"))}</h2><div class="card list">${s.by_bank.map((b) => `
      <button class="item" data-bank="${esc(b.bank)}"><span class="ic" aria-hidden="true">${glyph("landmark")}</span><span class="main"><span class="t">${esc(b.bank)}</span><span class="s">${esc(t("count.ops", { n: b.n }))}</span></span>
      <span class="amt num">${money(b.total, "KGS", true)}</span></button>`).join("")}</div>` : ""}
    ${s.top_merchants.length ? `<h2>${esc(t("overview.merchants"))}</h2><div class="card list">${s.top_merchants.map((x) => `
      <button class="item" data-q="${esc(x.merchant)}"><span class="main"><span class="t">${esc(x.merchant)}</span><span class="s">${esc(t("count.times", { n: x.n }))}</span></span>
      <span class="amt num">${money(x.total, "KGS", true)}</span></button>`).join("")}</div>` : ""}`;

  dayPicker($("#chart"), $("#day-amount"), day0, elapsed, dayText);
  $("#go-inbox")?.addEventListener("click", () => { st.tab = "inbox"; route(); });
  $$("[data-cat]", v).forEach((e) => e.onclick = () => { st.filter = { category_id: e.dataset.cat }; st.q = ""; st.tab = "list"; route(); });
  $$("[data-bank]", v).forEach((e) => e.onclick = () => { st.filter = { bank: e.dataset.bank }; st.q = ""; st.tab = "list"; route(); });
  $$("[data-q]", v).forEach((e) => e.onclick = () => { st.filter = {}; st.q = e.dataset.q; st.tab = "list"; route(); });
}, overview);

/** A tap, a drag or the arrow keys pick a day on the chart; its total is written above the bars. */
function dayPicker(chart, out, day, last, text) {
  const bars = [...chart.children];
  const pick = (d) => {
    day = Math.min(last, Math.max(1, d));
    bars.forEach((b, i) => b.classList.toggle("sel", i === day - 1));
    out.textContent = text(day);
    chart.setAttribute("aria-valuenow", day); chart.setAttribute("aria-valuetext", text(day));
  };
  const at = (e) => { const r = chart.getBoundingClientRect(); pick(Math.floor((e.clientX - r.left) / r.width * bars.length) + 1); };
  chart.onpointerdown = at;
  chart.onpointermove = (e) => { if (e.buttons) at(e); };
  chart.onkeydown = (e) => {
    const to = { ArrowLeft: day - 1, ArrowDown: day - 1, ArrowRight: day + 1, ArrowUp: day + 1, Home: 1, End: last }[e.key];
    if (to !== undefined) { e.preventDefault(); pick(to); }
  };
  pick(day);
}
