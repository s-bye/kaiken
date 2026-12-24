// JSON API: every call carries `Authorization: tma <initData>` (D-013); 401/403/503 show the gate.
import { tg } from "./core.js";
import { t } from "./i18n.js";
import { renderGate } from "./shell.js";

export async function api(path, opts = {}) {
  let r, data;
  try {
    r = await fetch(path, { ...opts,
      headers: { "Content-Type": "application/json", Authorization: `tma ${tg?.initData || ""}` },
      body: opts.body && typeof opts.body !== "string" ? JSON.stringify(opts.body) : opts.body });
    data = (r.headers.get("content-type") || "").includes("json") ? await r.json() : await r.text();
  } catch { throw new Error(t("err.network")); }
  if (r.status === 401 || r.status === 403 || r.status === 503) {
    renderGate(t(r.status === 403 ? "gate.denied" : "gate.failed"));
    throw Object.assign(new Error(String(r.status)), { gate: true });   // the gate already says it
  }
  if (!r.ok) throw new Error(typeof data?.detail === "string" ? data.detail : t("err.server"));   // a 422 detail is a list
  return data;
}
