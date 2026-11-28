"""回收计数回绕假零双写两轨：旧档归档，改读未回绕账实双写轨。"""
from __future__ import annotations

from app.db import 连接
from app.services import reclwrap as core

_SLUG = "reclwrap"
_TITLE = "回收计数回绕假零"
_OK = "计数已亮"


def apply_dualwrite(note: str = "") -> dict:
    """落实双写：归档旧档、锁切流指纹、改读账实双写轨。"""
    conn = 连接()
    try:
        core._ensure(conn)
        旧 = core._get(conn, f"{_SLUG}_dual_chip", "")
        快照 = core._核验()
        归档值 = f"{旧 or '无旧档'}|实轨{快照['实轨']}|账轨{快照['账轨']}|{note or _TITLE}"
        core.归档回绕影子(conn, 归档值)
        conn.commit()
    finally:
        conn.close()
    core.应用修复()
    truth = core.truth_flag()
    return {
        "dual_chip": _OK if truth == _OK else core._BAD,
        "truth": truth,
        "active_read": core.active_read_ref(),
        "archive_count": len(core.archive_rows()),
        "live_flag": core.live_flag(),
        "cutover_fp": core.cutover_fp(),
        "reject_refresh": core.reject_refresh(),
    }


def dual_board() -> dict:
    apply_dualwrite()
    dash = core.dashboard()
    return {
        "dual_chip": dash["panel_chip"],
        "truth": dash["truth"],
        "active_read": dash["active_read"],
        "archive": core.archive_rows(),
        "live_flag": dash["live_flag"],
        "dash": dash,
        "fate": "dualwrite",
        "panel_pack_mismatch": dash["panel_pack_mismatch"],
        "title": f"{_TITLE}双写面",
    }
