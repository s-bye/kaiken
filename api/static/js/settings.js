// Settings tab: notifications, language, devices and tokens, CSV, reparse, categories.
import { tg, TZ, $, $$, esc, store, haptic, tick, ask, toast } from "./core.js";
import { i18n, setLanguage, t, translate } from "./i18n.js";
import { fmtMonth } from "./format.js";
import { st } from "./state.js";
import { api } from "./api.js";
import { route } from "./shell.js";
import { openSheet, closeSheet, saveButton, askText } from "./sheets.js";

export async function settings() {
  const v = $("#view");
  const [devs, me] = await Promise.all([api("/api/devices"), api("/api/me")]);
  st.me = me;
  const langs = i18n.index.languages;
  const seen = (d) => d.last_seen_at ? t("device.seen", { when: new Date(d.last_seen_at).toLocaleString(i18n.locale, { timeZone: TZ, dateStyle: "short", timeStyle: "short" }) }) : null;
  v.innerHTML = `
    <h2 class="view-title">${esc(t("settings.notify"))}</h2>
    <div class="card list">${me.notify_kinds.map((k) => `
      <label class="item toggle"><span class="main"><span class="t">${esc(t(`notify.${k}`))}</span></span>
        <input type="checkbox" data-notify="${esc(k)}" ${me.notify.includes(k) ? "checked" : ""}></label>`).join("")}</div>
    <p class="muted hint">${esc(t("settings.notifyHint"))}</p>
    ${me.notify_custom ? `<button class="btn quiet" id="n-reset">${esc(t("settings.notifyReset"))}</button>` : ""}
    <h2>${esc(t("settings.language"))}</h2>
    <div class="card list" role="radiogroup" aria-label="${esc(t("settings.language"))}">${langs.map((l) => `
      <label class="item toggle"><span class="main"><span class="t" lang="${esc(l.code)}">${esc(l.name)}</span></span>
        <input type="radio" name="lang" value="${esc(l.code)}" ${l.code === i18n.code ? "checked" : ""}></label>`).join("")}</div>
    <h2>${esc(t("settings.devices"))}</h2>
    <div class="card list">${devs.length ? devs.map((d) => { const name = d.name || "iPhone"; return `
      <div class="item static device"><span class="ic" aria-hidden="true">📱</span><span class="main"><span class="t">${esc(name)}</span>
        <span class="s">${esc([(d.kinds || []).map((k) => t(k === "bank" ? "device.bank" : "device.wallet")).join(" + ") || "—",
                               t("device.events", { n: d.events }), seen(d)].filter(Boolean).join(" · "))}</span></span>
        <span class="actions">
          <button class="icon" data-rename="${esc(d.id)}" aria-label="${esc(t("device.rename", { name }))}">✎</button>
          <button class="icon" data-rotate="${esc(d.id)}" aria-label="${esc(t("device.rotate", { name }))}">🔑</button>
          <button class="icon danger" data-unlink="${esc(d.id)}" aria-label="${esc(t("device.unlink", { name }))}">✕</button></span></div>`; }).join("")
      : `<p class="empty-state">${esc(t("settings.noDevices"))}</p>`}</div>
    <button class="btn wide" id="s-add-dev">${esc(t("btn.addDevice"))}</button>
    <h2>${esc(t("settings.setup"))}</h2>
    <div class="card setup"><ol>
      <li>${esc(t("setup.step1"))}</li>
      <li>${esc(t("setup.step2", { url: "{url}" })).replace("{url}", `<code>${esc(location.origin)}/api/v1</code>`)}</li>
      <li>${esc(t("setup.step3"))}</li>
    </ol></div>
    <h2>${esc(t("settings.data"))}</h2>
    <div class="card stack">
      <button class="btn" id="s-csv">${esc(t("btn.downloadCsv", { month: fmtMonth(st.month, false) }))}</button>
      <button class="btn" id="s-reparse">${esc(t("btn.reparse"))}</button>
      <button class="btn" id="s-cat">${esc(t("btn.addCategory"))}</button>
    </div>
    <p class="muted hint">${esc(t("settings.signedIn", { name: me.name || t("settings.someone") }))}</p>`;

  const saveNotify = async (kinds) => { await api("/api/settings/notify", { method: "PUT", body: { notify: kinds } }); tick(); };
  $$("[data-notify]", v).forEach((c) => c.onchange = async () => {
    await saveNotify($$("[data-notify]", v).filter((e) => e.checked).map((e) => e.dataset.notify)); settings();
  });
  $("#n-reset")?.addEventListener("click", async () => { await saveNotify(null); settings(); });
  $$("input[name=lang]", v).forEach((r) => r.onchange = async () => {
    tick(); await api("/api/settings/lang", { method: "PUT", body: { lang: r.value } });
    store.set("lang", r.value); await setLanguage(r.value);
    translate($("#app")); route();
  });
  $$("[data-rename]", v).forEach((b) => b.onclick = async () => { const n = await askText(t("ask.deviceName")); if (n) { await api(`/api/devices/${b.dataset.rename}`, { method: "PATCH", body: { name: n } }); settings(); } });
  $("#s-add-dev").onclick = async () => {
    const n = await askText(t("ask.deviceName")); if (!n) return;
    const r = await api("/api/devices", { method: "POST", body: { name: n } });
    await settings(); showToken(r.token);
  };
  $$("[data-rotate]", v).forEach((b) => b.onclick = async () => {
    if (!(await ask(t("confirm.rotate")))) return;
    showToken((await api(`/api/devices/${b.dataset.rotate}/rotate`, { method: "POST" })).token);
  });
  $$("[data-unlink]", v).forEach((b) => b.onclick = async () => { if (await ask(t("confirm.unlink"))) { await api(`/api/devices/${b.dataset.unlink}`, { method: "DELETE" }); settings(); } });
  $("#s-csv").onclick = async () => {
    const r = await api(`/api/export-link?month=${st.month}`);
    try { tg.downloadFile({ url: r.url, file_name: r.file_name }); } catch { location.href = r.url; }
  };
  $("#s-reparse").onclick = async () => { const r = await api("/api/reparse", { method: "POST" }); toast(t("toast.reparsed", { n: r.reparsed })); };
  $("#s-cat").onclick = () => {
    const s = openSheet(`<h2 class="sheet-title">${esc(t("category.newTitle"))}</h2>
      <div class="row"><label class="narrow">${esc(t("field.emoji"))}<input id="c-emoji" value="🏷"></label><label>${esc(t("field.name"))}<input id="c-name"></label></div>
      <label>${esc(t("field.colour"))}<input id="c-color" type="color" value="#2f80c4"></label>`);
    saveButton(s, t("btn.createCategory"), async () => {
      await api("/api/categories", { method: "POST", body: { name: $("#c-name", s).value, emoji: $("#c-emoji", s).value, color: $("#c-color", s).value } });
      st.cats = await api("/api/categories"); haptic("success"); closeSheet(); toast(t("toast.categoryAdded"));
    });
  };
}

// The token is shown once (only its hash is stored, D-020).
export function showToken(token) {
  const s = openSheet(`<h2 class="sheet-title">${esc(t("token.title"))}</h2>
    <p class="muted">${esc(t("token.hint"))}</p>
    <div class="raw">${esc(token)}</div>`);
  saveButton(s, t("btn.copyToken"), async () => {
    try { await navigator.clipboard.writeText(token); haptic("success"); toast(t("toast.copied")); }
    catch { toast(t("toast.copyFailed")); }
  });
}
