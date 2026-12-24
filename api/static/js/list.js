// Operations tab: search, filters, rows grouped by day. Rows are shared with the inbox.
import { $, $$, esc } from "./core.js";
import { t } from "./i18n.js";
import { money, kindName, catName, fmtTime, dayKey, fmtDay, fmtMonth, tint, catIcon, glyph } from "./format.js";
import { st } from "./state.js";
import { api } from "./api.js";
import { editSheet } from "./edit.js";
import { load } from "./views.js";

export const LIMIT = 1000;   // the most rows the API gives at once

export function txRow(x) {
  // a transfer between own accounts (D-028): no sign, the route instead of the bank
  const own = Boolean(x.pair_id);
  const route = own ? (x.direction === "out" ? [x.bank, x.pair_bank] : [x.pair_bank, x.bank]).map((b) => b || "?").join(" → ") : null;
  const title = own ? t("tx.ownTransfer") : x.merchant || kindName(x.kind) || x.raw_title || t("tx.noTitle");
  const sub = [own ? route : x.bank, x.card, fmtTime(x.occurred_at), x.source !== "push" ? t(`source.${x.source}`) : null].filter(Boolean).map(esc).join(" · ");
  const sign = own ? "" : x.direction === "in" ? "+" : x.direction === "out" ? "−" : "";
  return `<button class="item" data-id="${x.id}">
    <span class="ic" aria-hidden="true" style="background:${own ? "var(--chip)" : tint(x.color)}">${own ? glyph("repeat")
      : catIcon(x.category_code, x.emoji, x.color, x.direction === "in" ? "arrow-down-left" : "circle-dashed")}</span>
    <span class="main"><span class="t">${esc(title)}</span>
      <span class="s">${sub}${x.note ? " · " + esc(x.note) : ""}</span>
      ${x.raw_text ? `<span class="raw">${esc([x.raw_title, x.raw_text].filter(Boolean).join("\n"))}</span>` : ""}</span>
    <span class="amt num ${x.direction === "in" && !own ? "in" : ""}">${x.amount != null ? sign + money(x.amount, x.currency) : "?"}
      <small>${esc(catName(x.category, x.category_code) || kindName(x.kind))}</small></span></button>`;
}

/** Rows under day headings. The list may be cut at LIMIT: its last day is then incomplete and shows no total. */
export function groupByDay(rows) {
  const g = new Map();
  rows.forEach((x) => { const k = dayKey(x.occurred_at); if (!g.has(k)) g.set(k, []); g.get(k).push(x); });
  return [...g].map(([k, items], i) => {
    const whole = rows.length < LIMIT || i < g.size - 1;
    const out = items.filter((x) => x.direction === "out" && x.currency === "KGS" && x.status === "parsed" && !x.pair_id).reduce((a, x) => a + Number(x.amount), 0);
    return `<h3 class="day"><span>${esc(fmtDay(k))}</span><span class="num">${out && whole ? "−" + money(out, "KGS", true) : ""}</span></h3>
            <div class="card list">${items.map(txRow).join("")}</div>`;
  }).join("");
}

function fetchRows() {
  const p = new URLSearchParams({ month: st.month, status: "parsed", limit: LIMIT, ...st.filter });
  if (st.q) p.set("q", st.q);
  return api(`/api/transactions?${p}`);
}

function resultsHtml(rows) {
  if (rows.length) return groupByDay(rows) + (rows.length >= LIMIT ? `<p class="hint">${esc(t("list.limited", { n: LIMIT }))}</p>` : "");
  if (!st.q && !Object.keys(st.filter).length) return `<p class="empty-state">${esc(t("list.empty"))}</p>`;
  return `<div class="empty-state"><p>${esc(t("list.nothing", { month: fmtMonth(st.month, false) }))}</p><button class="btn" id="clear-all">${esc(t("btn.clearSearch"))}</button></div>`;
}

function bindResults(rows) {
  const box = $("#results");
  bindRows(box, rows);
  $("#clear-all", box)?.addEventListener("click", () => { st.filter = {}; st.q = ""; list(); });
}

export const list = () => load(fetchRows, (rows) => {
  const v = $("#view");
  const fCat = st.cats.find((c) => String(c.id) === String(st.filter.category_id));
  const fName = st.filter.category_id !== undefined ? (fCat ? catName(fCat.name, fCat.code) : t("category.none"))
              : st.filter.bank || null;
  v.innerHTML = `
    <h2 class="view-h1">${esc(fmtMonth(st.month))}</h2>
    <label class="search-wrap"><svg aria-hidden="true" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><circle cx="11" cy="11" r="6.5"/><path d="M16 16l4 4"/></svg>
      <span class="sr-only">${esc(t("list.search"))}</span>
      <input class="search" id="q" type="search" placeholder="${esc(t("list.search"))}" value="${esc(st.q)}"></label>
    ${fName ? `<div class="chips"><button class="chip on" id="clear-f" aria-label="${esc(t("list.clearFilter", { name: fName }))}">${esc(fName)} ✕</button></div>` : ""}
    <div id="results">${resultsHtml(rows)}</div>`;
  let timer; $("#q").oninput = (e) => { st.q = e.target.value.trim(); clearTimeout(timer); timer = setTimeout(() => { if ($("#q")) search(); }, 300); };
  $("#clear-f")?.addEventListener("click", () => { st.filter = {}; list(); });
  bindResults(rows);
}, list);

// typing redraws the rows only: the field itself stays, with every letter typed while the answer was on its way
const search = () => load(fetchRows, (rows) => { $("#results").innerHTML = resultsHtml(rows); bindResults(rows); }, search, "#results");

export function bindRows(v, rows) {
  const byId = Object.fromEntries(rows.map((r) => [r.id, r]));
  $$("[data-id]", v).forEach((e) => e.onclick = () => editSheet(byId[e.dataset.id]));
}
