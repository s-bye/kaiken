// Loading a view (R-035): only the latest request may draw, so a slow answer never lands on another month or tab,
// and a failed one says so and offers a retry instead of leaving the old numbers under a new title.
import { $, esc } from "./core.js";
import { t } from "./i18n.js";

let turn = 0, entering = false, enterTimer;

/** A tab or month was chosen: until its data is here, what is on screen is dimmed and can't be pressed. */
export function opening() {
  const v = $("#view");
  entering = true; v.setAttribute("aria-busy", "true");
  if (!v.children.length) v.innerHTML = `<p class="empty-state">${esc(t("load.loading"))}</p>`;
}

/** get() the data, then draw(data); `target` is the element that shows a failure, `retry` repeats the whole thing. */
export async function load(get, draw, retry, target = "#view") {
  const mine = ++turn;
  let data, failed = false;
  try { data = await get(); } catch (e) { failed = true; if (!e.gate) console.warn(e); }
  const v = $("#view"), box = $(target);
  if (mine !== turn || !v || !box) return;   // a newer request, or the gate took the screen
  v.removeAttribute("aria-busy");
  if (failed) {
    entering = false;
    box.innerHTML = `<div class="empty-state" role="alert"><p>${esc(t("load.failed"))}</p><button class="btn" id="retry">${esc(t("btn.retry"))}</button></div>`;
    $("#retry", box).onclick = retry;
    return;
  }
  if (entering) {   // the opened view's blocks rise once (style.css); later redraws stay still
    entering = false; v.classList.add("enter"); clearTimeout(enterTimer);
    enterTimer = setTimeout(() => v.classList.remove("enter"), 1400);
  }
  draw(data);
}
