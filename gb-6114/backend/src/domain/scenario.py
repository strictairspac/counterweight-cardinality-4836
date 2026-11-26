from statistics import mean

from .estimates import JointEstimator, q_error
from .fixtures import FIXTURES
from .inputs import parse
from .lot_table import actual_count, inspection_table, joint_frequencies
from src.config.settings import PROBE_TIMEOUT_MS


CONFIG = {
    "title": "铅绳梯检·货梯配重检索估算",
    "team": "铅绳梯检 11 人来料测量与井道复核组",
    "description": "用已校准批次预估组合公差复检清单的大小，拿待查库的真实结果校核单列估算与联合高频项。",
    "direction": "查询基数与相关列统计",
    "mechanism": "比较独立性基线和联合 MCV 估算，用真实 MySQL 双条件查询验核。",
    "modules": ["配重工装台", "批次与复检条件", "基数估算", "复检容量证明"],
    "unit": "检测批次",
    "max_parameter": 64,
    "default_parameter": 2,
    "parameter_label": "联合统计保留的档位对",
    "facts": ["双档位", "独立性估算", "联合高频项"],
    "palette": 14,
    "fixture": "counterweights-2411-calibration.json",
}


def validate(payload):
    parse(payload)


def run(payload, parameter, db, meter=None):
    calibration, inspection, checks = parse(payload)
    inspection_size = sum(cell.count for cell in inspection)
    rows = []
    base_errors = []
    joint_errors = []
    measured = failed = denied = 0
    with inspection_table(db, calibration, inspection) as table:
        estimator = JointEstimator(joint_frequencies(db, table), parameter)
        for ordinal, check in enumerate(checks, 1):
            independent = float(inspection_size * estimator.independent(check.mass, check.slot))
            joint = float(inspection_size * estimator.joint(check.mass, check.slot))
            row = {
                "复检号": check.code,
                "重量档": check.mass,
                "槽宽档": check.slot,
                "独立估算": round(independent, 2),
                "联合估算": round(joint, 2),
            }
            # The meter settles each query against the shift budget: it may
            # authorise the measurement, refuse it as 额度不足, or report a
            # charged failure (查库失败) such as a timeout.
            if meter is None:
                outcome, actual, detail = "实测结果", actual_count(db, table, check, PROBE_TIMEOUT_MS), None
            else:
                outcome, actual, detail = meter.measure(
                    check, ordinal, lambda: actual_count(db, table, check, PROBE_TIMEOUT_MS)
                )
            if outcome == "实测结果":
                measured += 1
                base_errors.append(q_error(independent, actual))
                joint_errors.append(q_error(joint, actual))
                row.update({
                    "查库状态": outcome,
                    "数据库实测": actual,
                    "独立 Q-error": round(base_errors[-1], 3),
                    "联合 Q-error": round(joint_errors[-1], 3),
                })
            else:
                if outcome == "额度不足":
                    denied += 1
                else:
                    failed += 1
                row.update({
                    "查库状态": outcome,
                    "数据库实测": None,
                    "独立 Q-error": None,
                    "联合 Q-error": None,
                })
                if detail:
                    row["说明"] = detail
            rows.append(row)
    realized = measured + failed + denied
    metrics = {"计划查询": len(checks), "实测查询": measured, "查库失败": failed, "额度不足": denied}
    if not base_errors:
        return {
            "summary": f"已核验 {realized} 条双条件查询，实测 {measured} 条。本批次没有取得实测结果，无法给出 Q-error 对比。",
            "metrics": {**metrics, "独立平均误差": None, "联合平均误差": None},
            "rows": rows,
        }
    base_mean, joint_mean = round(mean(base_errors), 3), round(mean(joint_errors), 3)
    coverage = f"实测 {measured}/{realized}"
    if failed or denied:
        coverage += f"（查库失败 {failed}，额度不足 {denied}）"
    return {
        "summary": f"已核验 {realized} 条双条件查询，{coverage}。平均 Q-error 从 {base_mean:g} 变为 {joint_mean:g}，最优值为 1。",
        "metrics": {**metrics, "独立平均误差": base_mean, "联合平均误差": joint_mean},
        "rows": rows,
    }
