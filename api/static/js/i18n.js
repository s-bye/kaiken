// Words from static/i18n/<code>.json, listed in static/i18n/index.json (D-024). A new language = one file + one line there.
// The chosen language is stored on the user (D-025), so the bot writes in it too; localStorage only avoids a flash.
import { tg, $$, store } from "./core.js";

export const i18n = { index: null, code: "", locale: "ru-RU", dict: {}, base: {}, plural: null };
export async function loadJson(path) { const r = await fetch(path, { cache: "no-cache" }); if (!r.ok) throw new Error(path); return r.json(); }
export async function setLanguage(code) {
  i18n.index = i18n.index || await loadJson("/static/i18n/index.json");
  const langs = i18n.index.languages, def = i18n.index.default;
  const lang = langs.find((l) => l.code === code) || langs.find((l) => l.code === def);
  if (!Object.keys(i18n.base).length) i18n.base = await loadJson(`/static/i18n/${def}.json`);
  i18n.dict = lang.code === def ? i18n.base : await loadJson(`/static/i18n/${lang.code}.json`);
  Object.assign(i18n, { code: lang.code, locale: lang.locale });
  i18n.plural = new Intl.PluralRules(lang.locale);
  document.documentElement.lang = lang.code;
  document.title = t("app.title");
}
export function preferredLanguage() {
  const saved = store.get("lang");
  if (saved) return saved;
  return (tg?.initDataUnsafe?.user?.language_code || "").slice(0, 2);
}
// t("key", {n: 3, name: "x"}): a missing key falls back to the default language, then to the key itself.
export function t(key, vars = {}) {
  let v = i18n.dict[key] ?? i18n.base[key] ?? key;
  if (typeof v === "object") v = v[i18n.plural.select(Number(vars.n ?? 0))] ?? v.other;
  return v.replace(/\{(\w+)\}/g, (_, k) => (vars[k] ?? `{${k}}`));
}
export function translate(root) {
  $$("[data-i18n]", root).forEach((e) => { e.textContent = t(e.dataset.i18n); });
  $$("[data-i18n-aria]", root).forEach((e) => { e.setAttribute("aria-label", t(e.dataset.i18nAria)); });
}
