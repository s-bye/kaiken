// The app state shared by the views.
import { curMonth } from "./format.js";

export const st = { me: null, month: curMonth(), tab: "overview", cats: [], filter: {}, q: "", unconfirmed: false };
