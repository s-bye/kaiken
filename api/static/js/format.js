// Numbers, money, months, days and times in the user's locale; day boundaries in Asia/Bishkek (invariant 6).
import { TZ, CUR, esc } from "./core.js";
import { i18n, t } from "./i18n.js";

// 1 250 and 1 250,50, never 1 250,5
export const num = (n) => new Intl.NumberFormat(i18n.locale, { minimumFractionDigits: Number.isInteger(n) ? 0 : 2, maximumFractionDigits: 2 }).format(n);
export const nf0 = () => new Intl.NumberFormat(i18n.locale, { maximumFractionDigits: 0 });
export const curName = (cur) => (cur === "KGS" ? t("currency.KGS") : CUR[cur] || cur || "");
export const money = (a, cur = "KGS", round = false) => `${round ? nf0().format(Number(a || 0)) : num(Number(a || 0))} ${curName(cur)}`.trim();
export const kindName = (k) => (k ? t(`kind.${k}`) : "");
// a category's soft tint for its icon circle (canvas "Soft"); only a plain hex colour reaches the style attribute
const HEX = /^#[0-9a-f]{3,8}$/i;
export const tint = (color) => (HEX.test(color || "") ? `color-mix(in srgb, ${color} 16%, var(--card))` : "var(--chip)");

// Line icons for the default categories (Lucide, ISC: static/icons/LICENSE), drawn in the category's colour.
// A user's own category keeps its emoji; so do bot messages, which are plain text.
const CAT_ICONS = {
  groceries: "shopping-cart", cafes: "utensils", food_delivery: "bike", transport: "car-taxi-front", fuel: "fuel",
  mobile_internet: "smartphone", utilities: "lightbulb", health: "pill", marketplaces: "package", clothing: "shirt",
  entertainment: "gamepad-2", subscriptions: "calendar-sync", transfers: "arrow-left-right", cash: "banknote",
  fees: "receipt", other: "ellipsis",
};
export const glyph = (name, color) =>
  `<i class="glyph" style="--g:url(/static/icons/${name}.svg)${HEX.test(color || "") ? `;--c:${color}` : ""}"></i>`;
/** The inside of a category's icon circle: its line icon, else its emoji (escaped). */
export const catIcon = (code, emoji, color, fallback = "circle-dashed") =>
  CAT_ICONS[code] ? glyph(CAT_ICONS[code], color) : emoji ? esc(emoji) : glyph(fallback, color);
// "сегодня 12:15", "вчера 09:15", "пт, 21 ноября 19:15"
export const fmtWhen = (iso) => { const d = fmtDay(dayKey(iso)); return `${d[0].toLowerCase()}${d.slice(1)} ${fmtTime(iso)}`; };
// a default category has a code and takes its name from the dictionary (D-026); the user's own keeps its name
export const catName = (name, code) => { if (code) { const k = `category.${code}`, v = t(k); if (v !== k) return v; } return name; };
export function curMonth(d = new Date()) {
  const p = new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit" }).formatToParts(d);
  return `${p.find((x) => x.type === "year").value}-${p.find((x) => x.type === "month").value}`;
}
export function shiftMonth(m, k) { const [y, mo] = m.split("-").map(Number); const d = new Date(Date.UTC(y, mo - 1 + k, 1)); return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`; }
// "Ноябрь 2026" as a title, "ноябрь 2026" inside a sentence (English capitalises months anyway)
export const fmtMonth = (m, title = true) => { const s = new Date(m + "-15").toLocaleDateString(i18n.locale, { month: "long", year: "numeric" }).replace(" г.", ""); return title ? s[0].toUpperCase() + s.slice(1) : s; };
export const fmtTime = (iso) => new Date(iso).toLocaleTimeString(i18n.locale, { timeZone: TZ, hour: "2-digit", minute: "2-digit" });
export const dayKey = (iso) => new Date(iso).toLocaleDateString("en-CA", { timeZone: TZ });
export const fmtDay = (key) => {
  const today = dayKey(new Date().toISOString()), y = dayKey(new Date(Date.now() - 864e5).toISOString());
  if (key === today) return t("day.today"); if (key === y) return t("day.yesterday");
  return new Date(key + "T12:00:00").toLocaleDateString(i18n.locale, { weekday: "short", day: "numeric", month: "long" });
};
export const fmtDate = (key) => new Date(key + "T12:00:00").toLocaleDateString(i18n.locale, { day: "numeric", month: "long" });
export const localInput = (iso) => { const d = iso ? new Date(iso) : new Date(); const p = (n) => String(n).padStart(2, "0");
  const s = new Date(d.toLocaleString("en-US", { timeZone: TZ })); return `${s.getFullYear()}-${p(s.getMonth() + 1)}-${p(s.getDate())}T${p(s.getHours())}:${p(s.getMinutes())}`; };
export const toIso = (local) => local ? `${local}:00+06:00` : null;
