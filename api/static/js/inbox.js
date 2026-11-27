// Inbox tab: unparsed operations waiting to be sorted.
import { $, esc } from "./core.js";
import { t } from "./i18n.js";
import { api } from "./api.js";
import { setBadge } from "./shell.js";
import { groupByDay, bindRows } from "./list.js";

export async function inbox() {
  const v = $("#view");
  const rows = await api(`/api/transactions?status=unparsed`);
  setBadge(rows.length);
  v.innerHTML = `<h2 class="view-title">${esc(t("inbox.title"))}</h2>
    <p class="muted hint">${esc(t("inbox.hint"))}</p>
    ${rows.length ? groupByDay(rows) : `<p class="empty-state">${esc(t("inbox.empty"))}</p>`}`;
  bindRows(v, rows);
}
