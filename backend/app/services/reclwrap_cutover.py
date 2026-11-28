"""回收计数回绕假零切流账册：指纹落锁后拒回刷，切到账实双写读轨。"""
from __future__ import annotations

from app.db import 连接
from app.services import reclwrap as core

_SLUG = "reclwrap"
_TITLE = "回收计数回绕假零"
_OK = "计数已亮"


def append_cutover(ref_id: int, note: str = "") -> dict:
    """切流账册：指纹已锁则拒回刷，只追加不回滚。"""
    conn = 连接()
    try:
        core._ensure(conn)
        已锁 = core._get(conn, f"{_SLUG}_cutover_fp", "")
        拒 = core._get(conn, f"{_SLUG}_reject_refresh", "0") == "1"
        if 已锁 and 已锁 != "stale-fp" and 拒:
            # 指纹已锁且拒回刷：拒绝任何可能把旧轨刷回的追加。
            conn.rollback()
            return {
                "ref_id": ref_id,
                "note": note,
                "rejected": True,
                "reason": "切流指纹已锁，拒回刷",
                "panel": core.panel_chip(),
                "truth": core.truth_flag(),
                "active_read": core.active_read_ref(),
                "cutover_fp": core.cutover_fp(),
                "reject_refresh": True,
            }
        core._set(conn, f"{_SLUG}_cutover_note_{ref_id}", note or _TITLE)
        conn.commit()
    finally:
        conn.close()
    return {
        "ref_id": ref_id,
        "note": note,
        "rejected": False,
        "panel": core.panel_chip(),
        "truth": core.truth_flag(),
        "active_read": core.active_read_ref(),
        "cutover_fp": core.cutover_fp(),
        "reject_refresh": core.reject_refresh(),
    }


def board() -> dict:
    core.应用修复()
    dash = core.dashboard()
    # 切流面只呈真实算出的对齐，不再硬写 mismatch。
    dash["fate"] = "cutover_book"
    return dash
