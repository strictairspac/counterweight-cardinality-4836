import { api } from "../api/workbench.js";
import { empty, pageHeading, section } from "../components/common/panel.js";
import { shiftBadge } from "../components/common/quota.js";
import { table } from "../components/common/table.js";
import { el } from "../utils/dom.js";
import { time } from "../utils/format.js";

function reconciliation(shift, batches, charged) {
  const matched = charged === shift.issued;
  const rows = batches.map(batch => [
    el("a", {href: `#runs/${batch.run_id}`}, `#${batch.run_id}`),
    batch.planned, batch.granted, batch.charged, batch.released, batch.denied,
    time(batch.accepted_at),
  ]);
  return el("div", {class: "stack"},
    el("p", {"data-testid": "reconcile-status", class: matched ? "state-done" : "state-failed"},
      matched
        ? `对账一致：各批次已扣 ${charged} 次，等于本班已授权 ${shift.issued} 次。`
        : `对账不一致：各批次已扣 ${charged} 次，本班已授权 ${shift.issued} 次。`),
    batches.length ? table(["批次", "计划", "获批", "已扣", "退回", "额度不足", "接单时间"], rows, "班次扣次对账") :
      empty("本班还没有批次。"));
}

export async function shiftsPage(config, route) {
  const [list, current] = await Promise.all([api.shifts(), api.currentShift()]);
  const key = route.key || list[0]?.shift_key || current.shift_key;
  const report = await api.shift(key).catch(() => null);
  const shift = report?.shift ?? (key === current.shift_key ? current : null);
  if (!shift) {
    return el("div", {class: "page"}, pageHeading("班次额度", null), empty("该班次没有任何批次记录。"),
      el("a", {href: "#shifts"}, "返回班次列表"));
  }
  const options = el("select", {"aria-label": "选择班次", onchange: event => { location.hash = `shifts/${event.target.value}`; }},
    list.map(item => el("option", {value: item.shift_key, selected: item.shift_key === key},
      `${item.shift_key} · 授权 ${item.issued}/${item.quota}`)));
  return el("div", {class: "page"},
    pageHeading("班次查库额度与对账", "批次按接单班次扣次，额度按次数而非批次数上限。", options),
    shiftBadge(shift),
    section("按批次对账", reconciliation(shift, report?.batches ?? [], report?.charged_total ?? 0)));
}
