// Inbox tab: unparsed operations waiting to be sorted.
import { $, esc } from "./core.js";
import { t } from "./i18n.js";
import { api } from "./api.js";
import { setBadge } from "./shell.js";
import { LIMIT, groupByDay, bindRows } from "./list.js";
import { load } from "./views.js";

export const inbox = () => load(() => api(`/api/transactions?status=unparsed&limit=${LIMIT}`), (rows) => {
  const v = $("#view");
  setBadge(rows.length);
  v.innerHTML = `<h2 class="view-title">${esc(t("inbox.title"))}</h2>
    <p class="muted hint">${esc(t("inbox.hint"))}</p>
    ${rows.length ? groupByDay(rows) : `<p class="empty-state">${esc(t("inbox.empty"))}</p>`}`;
  bindRows(v, rows);
}, inbox);
