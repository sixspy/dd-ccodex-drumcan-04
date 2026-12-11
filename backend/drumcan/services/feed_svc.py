"""投喂与预览的入口。预览不落库，投喂才写册或写匣。

drumcan-04 甲路径：过滤裁定在 :mod:`drumcan.services.decode_svc` 统一完成，
正式册写入前再用库里的原掩码复核一次；任何掩码拒收标识都只能进废帧匣，
绝不净增正式录包册。
"""

from __future__ import annotations

from drumcan.canfd.filter_gate import gate_allows_report
from drumcan.canfd.reasons import pack
from drumcan.services.decode_svc import judge
from drumcan.services.guard_svc import bump_retry, commit_folio
from drumcan.services.scrap_svc import write_scrap


def _slim(report: dict, keep_stream: bool) -> dict:
    data = dict(report)
    wire = dict(data.get("wire") or {}) if data.get("wire") else None
    if wire is not None and not keep_stream:
        wire.pop("dynamic_stuffed", None)
        wire.pop("fields", None)
    data["wire"] = wire
    if not keep_stream:
        data.pop("cut_watch", None)
    return data


def _scrap_envelope(report: dict, scrap_id: int) -> dict:
    return {
        "ok": True,
        "disposition": "scrap",
        "would": "scrap",
        "persisted": True,
        "folio_id": None,
        "scrap_id": scrap_id,
        "acceptance": report.get("acceptance"),
        "report": _slim(report, False),
    }


def ingest(conn, body: dict, operator_name: str, persist: bool) -> dict:
    report = judge(conn, body)
    if not persist:
        return {
            "ok": True,
            "disposition": "preview",
            "would": report["disposition"],
            "persisted": False,
            "folio_id": None,
            "scrap_id": None,
            "acceptance": report.get("acceptance"),
            "report": _slim(report, True),
        }
    if report["disposition"] == "retry":
        bumped = bump_retry(conn, int(report["retry_folio_id"]))
        return {
            "ok": True,
            "disposition": "retry",
            "would": "retry",
            "persisted": True,
            "folio_id": bumped["folio_id"],
            "scrap_id": None,
            "retry_count": bumped["retry_count"],
            "received_ms": bumped["received_ms"],
            "acceptance": report.get("acceptance"),
            "report": _slim(report, False),
        }
    if report["disposition"] != "folio":
        scrap_id = write_scrap(conn, report, operator_name)
        return _scrap_envelope(report, scrap_id)

    # 正式册写入前的最后一道原掩码复核：判定与落库之间过滤面若出现分歧，
    # 也绝不把掩码拒收标识写进正式录包册，整笔改走废帧匣。
    if not gate_allows_report(conn, report):
        existing = {item.get("code") for item in report.get("reasons", []) if isinstance(item, dict)}
        for code in ("filter_miss", "filter_mask_reject"):
            if code not in existing:
                report.setdefault("reasons", []).append(pack(code))
        report["disposition"] = "scrap"
        report["acceptance"] = {
            "verdict": "rejected",
            "tone": "bad",
            "mark": "掩码拒收 · 禁入正式录包册",
            "disposition": "scrap",
            "filter_decision": "reject",
            "filter_headline": "正式册落库前的原掩码复核未通过，整笔转入废帧匣。",
            "blocking_codes": [
                item.get("code") for item in report.get("reasons", []) if isinstance(item, dict)
            ],
        }
        scrap_id = write_scrap(conn, report, operator_name)
        return _scrap_envelope(report, scrap_id)

    folio_id = commit_folio(conn, report, operator_name)
    return {
        "ok": True,
        "disposition": "folio",
        "would": "folio",
        "persisted": True,
        "folio_id": folio_id,
        "scrap_id": None,
        "acceptance": report.get("acceptance"),
        "report": _slim(report, False),
    }
