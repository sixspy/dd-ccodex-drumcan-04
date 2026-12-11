"""切口 4：仲裁过滤漏放。正式路径用原掩码，这里只算出被挖掉低四位的对照掩码。

drumcan-04 定稿口径为甲路径：正式裁定（``drumcan.canfd.filter_gate``）只按
原掩码严格比对，本模块保持「只旁观、不改判」。

``inspect`` 先保留旧的单过滤表标量观察（快照里的 ``filter_value``/``filter_mask``，
通常是命中表或第一张表），再遍历快照携带的本通道全部过滤表，对每张表给出
strict 与放宽对照并聚合 ``any_would_leak``，使任意一张掩码的低位邻接样本
都能在仲裁过滤观察面上现形。
"""

from __future__ import annotations

from drumcan.canfd.arbitration import leaky_mask, mask_hit
from drumcan.canfd.cuts.witness import report

TITLE = "仲裁过滤漏放"


def _compare(arb: int, value: int, mask: int) -> dict:
    strict = mask_hit(arb, value, mask)
    widened = leaky_mask(mask)
    loose = mask_hit(arb, value, widened)
    return {
        "id_value": value,
        "id_mask": mask,
        "widened_mask": widened,
        "strict": strict,
        "loose": loose,
        "would_leak": loose and not strict,
    }


def inspect(snapshot: dict) -> dict:
    arb = snapshot.get("arb_id")
    value = snapshot.get("filter_value")
    mask = snapshot.get("filter_mask")
    extended = bool(snapshot.get("extended", False))
    scalar_ok = all(isinstance(item, int) and not isinstance(item, bool) for item in (arb, value, mask))

    filter_rows = snapshot.get("filters")
    filter_observations: list[dict] = []
    if isinstance(filter_rows, list) and isinstance(arb, int) and not isinstance(arb, bool):
        for item in filter_rows:
            if not isinstance(item, dict):
                continue
            try:
                row_ext = bool(item.get("extended", extended))
                if row_ext != extended:
                    continue
                cmp_row = _compare(arb, int(item["id_value"]), int(item["id_mask"]))
                cmp_row["label"] = item.get("label") or ""
                filter_observations.append(cmp_row)
            except (KeyError, TypeError, ValueError):
                continue

    any_strict = any(row["strict"] for row in filter_observations)
    any_would_leak = any(row["would_leak"] for row in filter_observations)

    if not scalar_ok:
        observation = {
            "comparable": False,
            "would_leak": False,
            "formal_rule": "original_mask_strict",
            "formal_decision": "unknown",
            "filters_checked": len(filter_observations),
            "any_would_leak": any_would_leak,
            "filter_observations": filter_observations,
        }
        return report(4, TITLE, "arbitration.leaky_mask", observation)

    scalar = _compare(arb, value, mask)
    # 标量口径维持旧字段；聚合口径补全其余过滤表。
    formal_accept = scalar["strict"] or any_strict
    observation = {
        "comparable": True,
        "strict": scalar["strict"],
        "loose": scalar["loose"],
        "widened_mask": scalar["widened_mask"],
        "would_leak": scalar["would_leak"],
        "formal_rule": "original_mask_strict",
        "formal_decision": "accept" if formal_accept else "reject",
        "low_nibble_gap_sealed": not (scalar["would_leak"] or any_would_leak),
        "filters_checked": len(filter_observations) or 1,
        "any_would_leak": any_would_leak or scalar["would_leak"],
        "filter_observations": filter_observations,
    }
    return report(4, TITLE, "arbitration.leaky_mask", observation)
