// Operations tab: search, filters, rows grouped by day. Rows are shared with the inbox.
import { $, $$, esc, tick } from "./core.js";
import { t } from "./i18n.js";
import { money, kindName, catName, fmtTime, dayKey, fmtDay, fmtMonth, tint, catIcon, glyph } from "./format.js";
import { st } from "./state.js";
import { api } from "./api.js";
import { editSheet } from "./edit.js";

export function txRow(x) {
  // a transfer between own accounts (D-028): no sign, the route instead of the bank
  const own = Boolean(x.pair_id);
  const route = own ? (x.direction === "out" ? [x.bank, x.pair_bank] : [x.pair_bank, x.bank]).map((b) => b || "?").join(" → ") : null;
  const title = own ? t("tx.ownTransfer") : x.merchant || kindName(x.kind) || x.raw_title || t("tx.noTitle");
  const sub = [own ? route : x.bank, x.card, fmtTime(x.occurred_at), x.source !== "push" ? t(`source.${x.source}`) : null].filter(Boolean).map(esc).join(" · ");
  const sign = own ? "" : x.direction === "in" ? "+" : x.direction === "out" ? "−" : "";
  const unconfirmed = x.status === "parsed" && !x.confirmed_at;
  return `<button class="item" data-id="${x.id}">
    <span class="ic" aria-hidden="true" style="background:${own ? "var(--chip)" : tint(x.color)}">${own ? glyph("repeat")
      : catIcon(x.category_code, x.emoji, x.color, x.direction === "in" ? "arrow-down-left" : "circle-dashed")}</span>
    <span class="main"><span class="t">${esc(title)}${unconfirmed ? ` <i class="dot" role="img" aria-label="${esc(t("list.notConfirmed"))}"></i>` : ""}</span>
      <span class="s">${sub}${x.note ? " · " + esc(x.note) : ""}</span>
      ${x.raw_text ? `<span class="raw">${esc([x.raw_title, x.raw_text].filter(Boolean).join("\n"))}</span>` : ""}</span>
    <span class="amt num ${x.direction === "in" && !own ? "in" : ""}">${x.amount != null ? sign + money(x.amount, x.currency) : "?"}
      <small>${esc(catName(x.category, x.category_code) || kindName(x.kind))}</small></span></button>`;
}

export function groupByDay(rows) {
  const g = new Map();
  rows.forEach((x) => { const k = dayKey(x.occurred_at); if (!g.has(k)) g.set(k, []); g.get(k).push(x); });
  return [...g].map(([k, items]) => {
    const out = items.filter((x) => x.direction === "out" && x.currency === "KGS" && x.status === "parsed" && !x.pair_id).reduce((a, x) => a + Number(x.amount), 0);
    return `<h3 class="day"><span>${esc(fmtDay(k))}</span><span class="num">${out ? "−" + money(out, "KGS", true) : ""}</span></h3>
            <div class="card list">${items.map(txRow).join("")}</div>`;
  }).join("");
}

export async function list() {
  const v = $("#view");
  const p = new URLSearchParams({ month: st.month, status: "parsed", ...st.filter });
  if (st.q) p.set("q", st.q);
  if (st.unconfirmed) p.set("unconfirmed", "true");
  const rows = await api(`/api/transactions?${p}`);
  const fCat = st.cats.find((c) => String(c.id) === String(st.filter.category_id));
  const fName = st.filter.category_id !== undefined ? (fCat ? catName(fCat.name, fCat.code) : t("category.none"))
              : st.filter.bank || null;
  v.innerHTML = `
    <h2 class="view-h1">${esc(fmtMonth(st.month))}</h2>
    <label class="search-wrap"><svg aria-hidden="true" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><circle cx="11" cy="11" r="6.5"/><path d="M16 16l4 4"/></svg>
      <span class="sr-only">${esc(t("list.search"))}</span>
      <input class="search" id="q" type="search" placeholder="${esc(t("list.search"))}" value="${esc(st.q)}"></label>
    <div class="chips">
      <button class="chip ${st.unconfirmed ? "" : "on"}" id="f-all" aria-pressed="${!st.unconfirmed}">${esc(t("list.all"))}</button>
      <button class="chip ${st.unconfirmed ? "on" : ""}" id="f-unconf" aria-pressed="${st.unconfirmed}">${esc(t("list.unconfirmed"))}</button>
      ${fName ? `<button class="chip on" id="clear-f" aria-label="${esc(t("list.clearFilter", { name: fName }))}">${esc(fName)} ✕</button>` : ""}
    </div>
    ${rows.length ? groupByDay(rows) : `<p class="empty-state">${esc(t(st.unconfirmed ? "list.allConfirmed" : "list.empty"))}</p>`}`;
  let timer; $("#q").oninput = (e) => { clearTimeout(timer); timer = setTimeout(() => { st.q = e.target.value; list().then(() => { const q = $("#q"); q.focus(); q.setSelectionRange(q.value.length, q.value.length); }); }, 300); };
  $("#f-all").onclick = () => { if (!st.unconfirmed) return; tick(); st.unconfirmed = false; list(); };
  $("#f-unconf").onclick = () => { if (st.unconfirmed) return; tick(); st.unconfirmed = true; list(); };
  $("#clear-f")?.addEventListener("click", () => { st.filter = {}; list(); });
  bindRows(v, rows);
}

export function bindRows(v, rows) {
  const byId = Object.fromEntries(rows.map((r) => [r.id, r]));
  $$("[data-id]", v).forEach((e) => e.onclick = () => editSheet(byId[e.dataset.id]));
}
