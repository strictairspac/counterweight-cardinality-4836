import { el } from "../../utils/dom.js";
import { time } from "../../utils/format.js";

export function shiftBadge(shift) {
  const ratio = shift.quota ? Math.max(0, shift.available) / shift.quota : 0;
  return el("div", {class: "shift-card", "data-shift": shift.shift_key, "data-available": shift.available},
    el("div", {class: "shift-head"},
      el("strong", {}, "本班查库额度"),
      el("span", {class: `status ${shift.available > 0 ? "state-done" : "state-failed"}`},
        shift.available > 0 ? `剩余 ${shift.available} 次` : "额度已用完")),
    el("p", {class: "shift-window"}, `${shift.shift_key} · ${time(shift.starts_at)} — ${time(shift.ends_at)}`),
    el("div", {class: "meter", role: "img", "aria-label": `已用 ${shift.granted - shift.released} / ${shift.quota} 次`},
      el("span", {class: "meter-fill", style: `width:${Math.round((1 - ratio) * 100)}%`})),
    el("dl", {class: "shift-stats"},
      stat("上限", shift.quota), stat("已授权", shift.issued), stat("已占用", shift.granted - shift.released),
      stat("已退回", shift.released), stat("额度不足", shift.denied)));
}

function stat(label, value) {
  return el("div", {}, el("dt", {}, label), el("dd", {}, value));
}

export function quotaLine(quota) {
  if (!quota) return el("span", {}, "—");
  const settled = quota.denied ? ` · 额度不足 ${quota.denied} 次` : "";
  const released = quota.released ? ` · 退回 ${quota.released} 次` : "";
  return el("span", {}, `已扣 ${quota.charged}/${quota.granted} 次${released}${settled}`);
}
