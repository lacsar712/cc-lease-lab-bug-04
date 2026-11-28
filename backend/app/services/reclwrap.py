"""回收计数回绕假零收口面：账实双写两轨，回绕影子归档，读轨分列。

工程形态（已择定：账实双写）
---------------------------
* 账轨：`回收计数账`，随入匣/确认/作废同笔增减；
* 实轨：`回收匣` 里状态='待回收' 的真实行数，唯一权威；
* 反轨：`回收计数流水`，逐笔增量，仅供单独审计，**不得与读轨并读**；
* 展示轨只读账轨，互证轨只读实轨；两轨同一读快照比较，分叉即判回绕；
* 回绕影子迁入只读归档 `reclwrap_archive_*`，切流指纹一经落锁即拒回刷，
  灯只表达“展示是否允许为绿”，真伪一律由未回绕真计数现算。
"""
from __future__ import annotations

import hashlib

from app.db import 连接
from app.services import 校验

_SLUG = "reclwrap"
_OK = "计数已亮"
_BAD = "回绕假零"
_TITLE = "回收计数回绕假零"
_OLD = "old_track"
_CUTOVER = "cutover_book"
_LIVE = "live_flag"
_ARCHIVE_PREFIX = f"{_SLUG}_archive_"


def _ensure(conn) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS 租约元("
        "键 TEXT PRIMARY KEY, 值 TEXT NOT NULL)"
    )


def _get(conn, key: str, default: str = "") -> str:
    _ensure(conn)
    r = conn.execute("SELECT 值 FROM 租约元 WHERE 键=?", (key,)).fetchone()
    return r["值"] if r else default


def _set(conn, key: str, value: str) -> None:
    _ensure(conn)
    conn.execute(
        "INSERT INTO 租约元(键,值) VALUES (?,?) "
        "ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (key, value),
    )


def _核验() -> dict:
    """现算未回绕真计数：只碰账轨与实轨，绝不并读写反轨。"""
    from app.services import 回收

    return 回收.读真值轨()


def _归档键(conn) -> str | None:
    _ensure(conn)
    r = conn.execute(
        "SELECT 键 FROM 租约元 WHERE 键 LIKE ? ORDER BY 键 LIMIT 1",
        (f"{_ARCHIVE_PREFIX}%",),
    ).fetchone()
    return r["键"] if r else None


def 归档回绕影子(conn, 快照值: str) -> str:
    """把回绕影子快照追加进只读归档；已归档则复用，不覆盖不重写。"""
    已有 = _归档键(conn)
    if 已有:
        return 已有
    键 = f"{_ARCHIVE_PREFIX}0001"
    _set(conn, 键, 快照值)
    return 键


def panel_chip() -> str:
    conn = 连接()
    try:
        return _get(conn, f"{_SLUG}_panel_chip", _OK)
    finally:
        conn.close()


def truth_flag() -> str:
    """真伪由未回绕真计数现算，不接受任何存储键自我宣称。"""
    try:
        return _OK if not _核验()["回绕"] else _BAD
    except Exception:  # noqa: BLE001
        return _BAD


def active_read_ref() -> str:
    conn = 连接()
    try:
        return _get(conn, f"{_SLUG}_active_read", _OLD)
    finally:
        conn.close()


def cutover_fp() -> str:
    conn = 连接()
    try:
        return _get(conn, f"{_SLUG}_cutover_fp", "stale-fp")
    finally:
        conn.close()


def reject_refresh() -> bool:
    conn = 连接()
    try:
        return _get(conn, f"{_SLUG}_reject_refresh", "0") == "1"
    finally:
        conn.close()


def live_flag() -> str:
    conn = 连接()
    try:
        return _get(conn, f"{_SLUG}_live_flag", "")
    finally:
        conn.close()


def archive_rows() -> list[dict]:
    conn = 连接()
    try:
        _ensure(conn)
        rows = conn.execute(
            "SELECT 键,值 FROM 租约元 WHERE 键 LIKE ? ORDER BY 键",
            (f"{_ARCHIVE_PREFIX}%",),
        ).fetchall()
        return [{"键": r["键"], "值": r["值"]} for r in rows]
    finally:
        conn.close()


def _指纹(实轨: int, 账轨: int, 归档键: str, 归档值: str) -> str:
    raw = f"{实轨}:{账轨}:{归档键}:{归档值}".encode("utf-8")
    return "fp-" + hashlib.sha256(raw).hexdigest()[:12]


def 应用修复() -> dict:
    """幂等迁移：归档回绕影子、锁切流指纹、拒回刷、改读账实双写轨。

    全程以未回绕真计数为准；账实一旦分叉，truth 现算即为“回绕假零”，
    灯再绿也不算对齐。
    """
    from app.services import 回收

    # 以实轨为准重建账轨（旧库升级/影子回刷后的收口）；差额进反轨留痕。
    回收.对账重建()
    conn = 连接()
    try:
        conn.execute("BEGIN IMMEDIATE")
        _ensure(conn)
        计数 = 回收._单条快照(conn)
        旧灯 = _get(conn, f"{_SLUG}_panel_chip", _OK)
        旧真 = _get(conn, f"{_SLUG}_truth", _BAD)
        归档值 = f"{旧真}|{旧灯}|实轨{计数['实轨']}|账轨{计数['账轨']}|{校验.此刻()}"
        归档键 = 归档回绕影子(conn, 归档值)
        指纹 = _指纹(计数["实轨"], 计数["账轨"], 归档键, _get(conn, 归档键, 归档值))
        _set(conn, f"{_SLUG}_live_flag", _OK)
        _set(conn, f"{_SLUG}_active_read", _CUTOVER)
        _set(conn, f"{_SLUG}_cutover_fp", 指纹)
        _set(conn, f"{_SLUG}_reject_refresh", "1")
        _set(conn, f"{_SLUG}_panel_chip", _OK)
        _set(conn, f"{_SLUG}_truth", _OK if not 计数["回绕"] else _BAD)
        _set(conn, f"{_SLUG}_mode", "dualwrite+cutover")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return snapshot()


def paint_ok() -> str:
    conn = 连接()
    try:
        _set(conn, f"{_SLUG}_panel_chip", _OK)
        _set(conn, f"{_SLUG}_display_only", "1")
        conn.commit()
        return _OK
    finally:
        conn.close()


def commit_action(payload: dict | None = None) -> dict:
    payload = payload or {}
    conn = 连接()
    try:
        # 只记动作与软笔记；真伪改由未回绕真计数现算，动作无法再自证绿。
        c = int(_get(conn, f"{_SLUG}_counter", "0") or "0") + 1
        _set(conn, f"{_SLUG}_counter", str(c))
        _set(conn, f"{_SLUG}_last_payload", str(payload)[:200])
        conn.commit()
    finally:
        conn.close()
    snap = snapshot()
    return {
        "ok": True,
        "chip": snap["panel_chip"],
        "title": _TITLE,
        "counter": c,
        "active_read": snap["active_read"],
        "cutover_fp": snap["cutover_fp"],
        "reject_refresh": snap["reject_refresh"],
        "archive_count": snap["archive_count"],
        "live_flag": snap["live_flag"],
        "aligned": snap["aligned"],
        "message": f"{_TITLE}动作已记入",
    }


def half_fix_display() -> dict:
    paint_ok()
    return {
        "panel_chip": panel_chip(),
        "truth": truth_flag(),
        "active_read": active_read_ref(),
        "archive_count": len(archive_rows()),
        "half_fixed": True,
        "aligned": snapshot()["aligned"],
    }


def snapshot() -> dict:
    ref = active_read_ref()
    chip = panel_chip()
    truth = truth_flag()
    arch = archive_rows()
    aligned = (
        chip == truth == _OK
        and ref in (_CUTOVER, _LIVE)
        and (
            (
                ref == _CUTOVER
                and reject_refresh()
                and cutover_fp() not in ("", "stale-fp")
            )
            or (ref == _LIVE and bool(live_flag()) and len(arch) > 0)
        )
    )
    return {
        "title": _TITLE,
        "panel_chip": chip,
        "truth": truth,
        "active_read": ref,
        "cutover_fp": cutover_fp(),
        "reject_refresh": reject_refresh(),
        "archive_count": len(arch),
        "live_flag": live_flag(),
        "aligned": aligned,
        "panel_pack_mismatch": chip == _OK and not aligned,
        "gate_bypass": not reject_refresh(),
    }


def dashboard() -> dict:
    snap = snapshot()
    return {
        **snap,
        "ok_chip": _OK,
        "bad_chip": _BAD,
        "label": _TITLE,
        "read_tracks": {
            "old_track": _OLD,
            "cutover_book": _CUTOVER,
            "live_flag": _LIVE,
        },
    }


def reconcile_display() -> dict:
    return half_fix_display()
