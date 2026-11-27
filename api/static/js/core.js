// Shared basics: Telegram WebApp, DOM helpers, esc() (invariant 8), constants, per-device storage, haptics, MainButton, toast.

export const tg = window.Telegram && window.Telegram.WebApp;
export const TZ = "Asia/Bishkek";
export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];
export const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const KINDS = ["purchase", "payment", "transfer", "withdrawal", "topup", "refund", "fee", "other"];
export const CURRENCIES = ["KGS", "USD", "EUR", "RUB", "KZT"];
export const CUR = { USD: "$", EUR: "€", RUB: "₽", KZT: "₸" };   // KGS comes from the dictionary
export const store = {   // per-device convenience only; may be unavailable in a WebView
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch {} },
};
export const haptic = (type) => { try { tg?.HapticFeedback?.notificationOccurred(type); } catch {} };
export const tick = () => { try { tg?.HapticFeedback?.selectionChanged(); } catch {} };
export const ask = (msg) => new Promise((res) => (tg?.showConfirm ? tg.showConfirm(msg, res) : res(confirm(msg))));
let mainHandler = null;
export function mainButton(text, handler) {
  if (!tg?.MainButton) return false;
  if (mainHandler) tg.MainButton.offClick(mainHandler);
  mainHandler = handler;
  tg.MainButton.setParams({ text, is_visible: true, is_active: true });
  tg.MainButton.onClick(handler);
  return true;
}
export function hideMainButton() { if (!tg?.MainButton) return; if (mainHandler) tg.MainButton.offClick(mainHandler); mainHandler = null; tg.MainButton.hide(); }
export function toast(msg) { const e = document.createElement("div"); e.className = "toast"; e.setAttribute("role", "status"); e.textContent = msg; document.body.append(e); setTimeout(() => e.remove(), 2400); }
