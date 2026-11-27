// Bottom sheets: a double-bezel card that closes by ✕, Telegram's Back button, the backdrop or a pull down;
// the save action is a pill inside the sheet; a text prompt.
import { tg, $, esc, hideMainButton } from "./core.js";
import { t } from "./i18n.js";

const CLOSE_AT = 90;   // px pulled down that close the sheet

// While a sheet is open Telegram must not take a downward swipe as "minimize the Mini App" (Bot API 7.7):
// the pull goes to the sheet instead.
const tgSwipes = (on) => { try { on ? tg?.enableVerticalSwipes?.() : tg?.disableVerticalSwipes?.(); } catch {} };

/** Opens the sheet with `html` and returns its scrolling body; saveButton() puts the action under it. */
export function openSheet(html) {
  const s = $("#sheet");
  s.innerHTML = `<div class="sheet-core">
      <div class="sheet-bar"><div class="grab" aria-hidden="true"></div>
        <button type="button" class="icon sheet-close" aria-label="${esc(t("btn.close"))}"><svg aria-hidden="true" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg></button>
      </div><div class="sheet-body">${html}</div><div class="sheet-foot"></div></div>`;
  s.style.transform = ""; s.hidden = false; $("#sheet-bg").hidden = false;
  const body = $(".sheet-body", s);
  $(".sheet-close", s).onclick = closeSheet;
  pullToClose(s);
  tgSwipes(false);
  if (tg?.BackButton) { tg.BackButton.offClick(closeSheet); tg.BackButton.onClick(closeSheet); tg.BackButton.show(); }
  return body;
}

export function closeSheet() {
  const s = $("#sheet"); if (!s) return;
  s.hidden = true; s.style.transform = ""; $("#sheet-bg").hidden = true; hideMainButton();
  tgSwipes(true);
  if (tg?.BackButton) { tg.BackButton.offClick(closeSheet); tg.BackButton.hide(); }
}

// A pull down closes the sheet when its content is scrolled to the top; otherwise the content scrolls.
function pullToClose(s) {
  if (s.dataset.pull) return;   // the sheet element lives as long as the main screen: bind once
  s.dataset.pull = "1";
  let y0 = null, dy = 0;
  s.addEventListener("touchstart", (e) => {
    const c = $(".sheet-body", s);
    const onBar = e.target.closest(".sheet-bar");
    y0 = (onBar || !c || c.scrollTop <= 0) && !e.target.closest("input, select, textarea") ? e.touches[0].clientY : null; dy = 0;
  }, { passive: true });
  s.addEventListener("touchmove", (e) => {
    if (y0 === null) return;
    dy = e.touches[0].clientY - y0;
    if (dy <= 0) { s.classList.remove("dragging"); s.style.transform = ""; return; }
    e.preventDefault();   // the sheet follows the finger instead of the page or Telegram
    s.classList.add("dragging"); s.style.transform = `translateY(${dy}px)`;
  }, { passive: false });
  const end = () => {
    if (y0 === null) return;
    s.classList.remove("dragging");
    if (dy > CLOSE_AT) closeSheet(); else s.style.transform = "";
    y0 = null; dy = 0;
  };
  s.addEventListener("touchend", end); s.addEventListener("touchcancel", end);
}

/** The main action of a sheet: an accent pill with a knob, fixed under the scrolling body (canvas "Soft"). */
export function saveButton(body, text, handler) {
  hideMainButton();
  const b = document.createElement("button");
  b.type = "button"; b.className = "btn-save";
  b.innerHTML = `<span></span><span class="knob" aria-hidden="true"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg></span>`;
  b.firstChild.textContent = text;
  b.onclick = async () => {
    if (b.getAttribute("aria-busy") === "true") return;   // one save at a time
    b.setAttribute("aria-busy", "true");
    try { await handler(); } finally { b.removeAttribute("aria-busy"); }
  };
  body.closest(".sheet-core").querySelector(".sheet-foot").append(b);
  return b;
}

// prompt() is unreliable in Telegram's WebView: a small sheet instead.
export function askText(title, value = "") {
  return new Promise((resolve) => {
    const s = openSheet(`<h2 class="sheet-title">${esc(title)}</h2>
      <label>${esc(t("field.name"))}<input id="a-text" value="${esc(value)}" maxlength="40"></label>`);
    $("#a-text", s).focus();
    saveButton(s, t("btn.saveName"), () => { const val = $("#a-text", s).value.trim(); closeSheet(); resolve(val || null); });
  });
}
