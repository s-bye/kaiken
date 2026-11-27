// Expense tracker — Telegram Mini App (D-012), no build step: native ES modules in static/js/.
// Every string from notifications or the DB goes through esc() (invariant 8). Outside Telegram the page stays blank.
import { boot } from "./js/shell.js";

boot();
