// The operation sheet (canvas "Soft · Карточка операции"): the amount as a header, amount and merchant fields,
// category pills, the rest folded under "More"; confirm, show the source, hide, delete; save.
import { $, $$, esc, KINDS, CURRENCIES, haptic, tick, ask, toast } from "./core.js";
import { t } from "./i18n.js";
import { nf, money, kindName, catName, curName, tint, catIcon, fmtWhen, localInput, toIso } from "./format.js";
import { st } from "./state.js";
import { api } from "./api.js";
import { route } from "./shell.js";
import { openSheet, closeSheet, saveButton } from "./sheets.js";

const sign = (dir) => (dir === "in" ? "+" : dir === "out" ? "−" : "");

export function editSheet(x) {
  const isNew = !x;
  x = x || { direction: "out", kind: "purchase", currency: "KGS", source: "manual", status: "parsed" };
  let cat = x.category_id ?? null;
  const own = Boolean(x.pair_id);   // a transfer between own accounts (D-028)
  const route_ = own ? (x.direction === "out" ? [x.bank, x.pair_bank] : [x.pair_bank, x.bank]).map((b) => b || "?").join(" → ") : null;
  const chip = own ? route_ : [x.bank, x.card, x.source && x.source !== "push" ? t(`source.${x.source}`) : null].filter(Boolean).join(" · ");
  const title = own ? t("tx.ownTransfer") : x.merchant || kindName(x.kind) || x.raw_title || t("tx.noTitle");
  const big = (amount, dir, cur) => `${own ? "" : sign(dir)}${esc(nf().format(Number(amount || 0)))}<small>${esc(curName(cur))}</small>`;
  const meta = [x.balance != null ? t("meta.balance", { value: money(x.balance, x.currency) }) : null,
                x.confirmed_at ? t("meta.confirmed") : null].filter(Boolean).join(" · ");
  const openMore = isNew || x.status === "unparsed";

  const s = openSheet(`
    ${isNew ? `<h2 class="sheet-title">${esc(t("edit.new"))}</h2>` : `
    <header class="tx-head">
      ${chip ? `<span class="eyebrow">${esc(chip)}</span>` : ""}
      <h2 class="tx-amount num ${x.direction === "in" && !own ? "in" : ""}" id="e-big">${x.amount != null ? big(x.amount, x.direction, x.currency) : "?"}</h2>
      <p class="tx-sub">${esc(title)}${x.occurred_at ? ` · ${esc(fmtWhen(x.occurred_at))}` : ""}</p>
    </header>`}
    ${x.raw_text ? `<div class="raw">${esc([x.raw_title, x.raw_text].filter(Boolean).join("\n"))}</div>` : ""}
    <div class="grid2">
      <label>${esc(t("field.amount"))}<input id="e-amount" inputmode="decimal" value="${x.amount ?? ""}" placeholder="0"></label>
      <label>${esc(t("field.merchant"))}<input id="e-merchant" value="${esc(x.merchant || "")}" placeholder="${esc(t("field.merchantExample"))}"></label>
    </div>
    <fieldset><legend>${esc(t("field.category"))}</legend>
      <div class="cat-pills">${st.cats.map((c) => `<button type="button" class="cat-pill ${c.id === cat ? "on" : ""}" data-c="${c.id}" aria-pressed="${c.id === cat}"><span class="cat-ic" aria-hidden="true" style="background:${tint(c.color)}">${catIcon(c.code, c.emoji, c.color)}</span>${esc(catName(c.name, c.code))}</button>`).join("")}</div>
    </fieldset>
    ${!isNew ? `<label class="check"><input type="checkbox" id="e-rule"> ${esc(t("field.rule"))}</label>` : ""}
    <details class="more" ${openMore ? "open" : ""}><summary>${esc(t("edit.more"))}</summary><div class="more-body">
      <div class="grid2">
        <label>${esc(t("field.direction"))}<select id="e-dir"><option value="out" ${x.direction !== "in" ? "selected" : ""}>${esc(t("dir.out"))}</option><option value="in" ${x.direction === "in" ? "selected" : ""}>${esc(t("dir.in"))}</option></select></label>
        <label>${esc(t("field.currency"))}<select id="e-cur">${CURRENCIES.map((c) => `<option ${c === x.currency ? "selected" : ""}>${c}</option>`).join("")}</select></label>
      </div>
      <label>${esc(t("field.kind"))}<select id="e-kind">${KINDS.map((k) => `<option value="${k}" ${k === x.kind ? "selected" : ""}>${esc(kindName(k))}</option>`).join("")}</select></label>
      <label>${esc(t("field.when"))}<input id="e-when" type="datetime-local" value="${localInput(x.occurred_at)}"></label>
      <label>${esc(t("field.note"))}<input id="e-note" value="${esc(x.note || "")}"></label>
      ${!isNew && meta ? `<p class="muted meta">${esc(meta)}</p>` : ""}
    </div></details>
    ${!isNew ? `<div class="row wrap">
      ${x.status === "parsed" && !x.confirmed_at ? `<button type="button" class="btn small" id="e-confirm">${esc(t("btn.confirmTx"))}</button>` : ""}
      ${x.source !== "manual" ? `<button type="button" class="btn small" id="e-raw">${esc(t("btn.showSource"))}</button>` : ""}
      ${x.status !== "ignored" && x.source !== "manual" ? `<button type="button" class="btn small" id="e-ignore">${esc(t("btn.hideTx"))}</button>` : ""}
      <button type="button" class="btn small danger" id="e-del">${esc(t("btn.deleteTx"))}</button>
    </div>` : ""}`);

  $$("[data-c]", s).forEach((b) => b.onclick = () => {
    tick(); cat = cat === Number(b.dataset.c) ? null : Number(b.dataset.c);
    $$("[data-c]", s).forEach((e) => { const on = Number(e.dataset.c) === cat; e.classList.toggle("on", on); e.setAttribute("aria-pressed", on); });
  });
  const val = (id) => $(id, s).value.trim();
  // the header follows the amount, direction and currency as they are typed
  const redraw = () => {
    const e = $("#e-big", s); if (!e) return;
    const a = val("#e-amount").replace(/\s/g, "").replace(",", ".");
    e.innerHTML = a && !isNaN(Number(a)) ? big(a, val("#e-dir"), val("#e-cur")) : "?";
    e.classList.toggle("in", val("#e-dir") === "in" && !own);
  };
  ["#e-amount", "#e-dir", "#e-cur"].forEach((id) => $(id, s).addEventListener("input", redraw));

  const done = (msg) => { haptic("success"); if (msg) toast(msg); closeSheet(); route(); };
  saveButton(s, t("btn.saveTx"), async () => {
    const amount = val("#e-amount").replace(/\s/g, "").replace(",", ".");
    if (!amount || isNaN(Number(amount))) { haptic("error"); $("#e-amount", s).setAttribute("aria-invalid", "true"); return toast(t("toast.amount")); }
    const body = { amount, currency: val("#e-cur"), direction: val("#e-dir"), kind: val("#e-kind"), merchant: val("#e-merchant") || null,
                   note: val("#e-note") || null, occurred_at: toIso(val("#e-when")), category_id: cat };
    try {
      if (isNew) { await api("/api/transactions", { method: "POST", body }); return done(t("toast.added")); }
      const changed = {}; // only what changed, so `edited` isn't set without need
      if (Number(amount) !== Number(x.amount)) changed.amount = amount;
      for (const k of ["currency", "direction", "kind", "merchant", "note"]) if ((body[k] ?? null) !== (x[k] ?? null)) changed[k] = body[k];
      if (cat !== (x.category_id ?? null)) changed.category_id = cat;
      if (toIso(val("#e-when")) && localInput(x.occurred_at) !== val("#e-when")) changed.occurred_at = body.occurred_at;
      if (x.status === "unparsed") changed.status = "parsed";
      if ($("#e-rule", s)?.checked && cat) changed.apply_rule = true;
      const r = await api(`/api/transactions/${x.id}`, { method: "PATCH", body: changed });
      done(r.rule_applied_to > 1 ? t("toast.ruleApplied", { n: r.rule_applied_to }) : t("toast.saved"));
    } catch (e) { haptic("error"); toast(e.message); }
  });
  $("#e-confirm", s)?.addEventListener("click", async () => { await api(`/api/transactions/${x.id}`, { method: "PATCH", body: { confirmed: true } }); done(t("toast.confirmed")); });
  $("#e-ignore", s)?.addEventListener("click", async () => { await api(`/api/transactions/${x.id}`, { method: "PATCH", body: { status: "ignored" } }); done(t("toast.hidden")); });
  $("#e-del", s)?.addEventListener("click", async () => {
    if (!(await ask(t("confirm.delete")))) return;
    await api(`/api/transactions/${x.id}`, { method: "DELETE" }); haptic("warning"); toast(t("toast.deleted")); closeSheet(); route();
  });
  $("#e-raw", s)?.addEventListener("click", async () => {
    const r = await api(`/api/transactions/${x.id}/raw`);
    $("#e-raw", s).outerHTML = `<div class="raw full">${esc(JSON.stringify(r.payload, null, 2))}</div>`;
  });
}
