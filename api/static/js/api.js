// JSON API: every call carries `Authorization: tma <initData>` (D-013); 401/403/503 show the gate.
import { tg } from "./core.js";
import { t } from "./i18n.js";
import { renderGate } from "./shell.js";

export async function api(path, opts = {}) {
  const r = await fetch(path, { ...opts,
    headers: { "Content-Type": "application/json", Authorization: `tma ${tg?.initData || ""}` },
    body: opts.body && typeof opts.body !== "string" ? JSON.stringify(opts.body) : opts.body });
  const ct = r.headers.get("content-type") || "";
  const data = ct.includes("json") ? await r.json() : await r.text();
  if (r.status === 401 || r.status === 403 || r.status === 503) {
    renderGate(t(r.status === 403 ? "gate.denied" : "gate.failed"));
    throw new Error(String(r.status));
  }
  if (!r.ok) throw new Error((data && data.detail) || r.statusText);
  return data;
}
