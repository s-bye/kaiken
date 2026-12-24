// Boot, the main shell (month switch, tabs, FAB) and the router.
import { tg, $, $$, store, tick, hideMainButton, toast } from "./core.js";
import { i18n, setLanguage, preferredLanguage, t, translate } from "./i18n.js";
import { curMonth, shiftMonth, fmtMonth } from "./format.js";
import { st } from "./state.js";
import { api } from "./api.js";
import { dismiss } from "./sheets.js";
import { opening } from "./views.js";
import { overview } from "./overview.js";
import { list } from "./list.js";
import { inbox } from "./inbox.js";
import { editSheet } from "./edit.js";
import { settings } from "./settings.js";

export const mount = (id) => { const app = $("#app"); app.innerHTML = ""; app.append($("#" + id).content.cloneNode(true)); translate(app); return app; };
export function renderGate(text, retry) {
  hideMainButton(); mount("tpl-gate"); $("#gate-text").textContent = text;
  const b = $("#gate-retry"); b.hidden = !retry; b.onclick = retry;
}

export async function boot() {
  if (!tg?.initData) return;   // outside Telegram: nothing is shown
  tg.ready(); tg.expand();
  try { tg.setHeaderColor("secondary_bg_color"); tg.setBackgroundColor("secondary_bg_color"); } catch {}
  // Telegram's light/dark choice drives the Soft surfaces (highlights, glows) in style.css
  const applyScheme = () => { document.documentElement.dataset.scheme = tg.colorScheme === "dark" ? "dark" : "light"; };
  applyScheme(); try { tg.onEvent("themeChanged", applyScheme); } catch {}
  await setLanguage(preferredLanguage());
  await start();
}

async function start() {
  try {
    [st.me, st.cats] = await Promise.all([api("/api/me"), api("/api/categories")]);
    if (st.me.lang && st.me.lang !== i18n.code) { await setLanguage(st.me.lang); store.set("lang", i18n.code); }
  } catch (e) { if (!e.gate) renderGate(t("load.failed"), start); return; }
  renderMain();
  // opened from the bot's "Edit" button (/?tx=<id>) or a t.me link with startapp=tx_<id>
  const sp = tg.initDataUnsafe?.start_param || "";
  const txId = new URLSearchParams(location.search).get("tx") || (sp.startsWith("tx_") ? sp.slice(3) : null);
  if (txId) { try { editSheet(await api(`/api/transactions/${encodeURIComponent(txId)}`)); } catch (e) { toast(e.message); } }
}

function renderMain() {
  mount("tpl-main");
  $("#m-prev").onclick = () => { st.month = shiftMonth(st.month, -1); route(); };
  $("#m-next").onclick = () => { st.month = shiftMonth(st.month, 1); route(); };
  $$(".tabs button").forEach((b) => b.onclick = () => { tick(); st.tab = b.dataset.tab; if (st.tab !== "list") { st.filter = {}; st.q = ""; } route(); });
  $("#fab").onclick = () => editSheet(null);
  $("#sheet-bg").onclick = dismiss;
  route();
}

export function route() {
  opening();
  // the chip names the month on the overview and the tab on the list, which shows the month as its title (D-027 canvas)
  $("#m-label").textContent = st.tab === "list" ? t("tabs.list") : fmtMonth(st.month);
  $("#m-next").hidden = st.month >= curMonth();   // no next month yet: the button goes, the ‹ keeps to the edge
  $$(".tabs button").forEach((b) => { const on = b.dataset.tab === st.tab; b.classList.toggle("on", on); if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current"); });
  $(".top").hidden = st.tab === "inbox" || st.tab === "settings";
  ({ overview, list, inbox, settings })[st.tab]();
}

export function setBadge(n) { const b = $("#badge"); if (!b) return; b.hidden = !n; b.textContent = n > 99 ? "99+" : n; }
