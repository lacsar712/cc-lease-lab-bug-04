"""失败测丁：只改灯不改计数不得救绿，回绕影子须归档且拒回刷。"""
from __future__ import annotations


def _制造分叉() -> None:
    """把账轨压回 0，制造“灯绿但计数回绕假零”的假绿现场。"""
    from app.db import 连接

    conn = 连接()
    try:
        conn.execute("UPDATE 回收计数账 SET 值=0 WHERE 名='待回收'")
        conn.commit()
    finally:
        conn.close()


def test_半修只改灯不改计数仍失败(堆匣):
    堆匣(256)
    _制造分叉()

    from app.services import reclwrap

    # 只点灯：不得把真值一起点亮。
    reclwrap.paint_ok()
    snap = reclwrap.half_fix_display()
    assert snap["panel_chip"] == "计数已亮"
    assert snap["truth"] == "回绕假零", "只改灯却宣称计数已修"
    assert snap["aligned"] is False, "半修展示不得判齐套"

    # 真值轨仍读到 256，没有被回绕影子盖成 0。
    from app.services import 回收

    真值 = 回收.读真值轨()
    assert 真值["实轨"] == 256
    assert 真值["账轨"] == 0
    assert 真值["回绕"] is True

    # 展示轨拒绝回刷：账轨与实轨分叉时，不得拿回绕影子刷成假绿。
    展示 = 回收.读展示计数()
    assert 展示["拒绝回刷"] is True

    # 落实修复后：影子归档、指纹落锁、拒回刷、真值转正。
    终 = reclwrap.应用修复()
    assert 终["truth"] == "计数已亮"
    assert 终["aligned"] is True
    assert 终["active_read"] == "cutover_book"
    assert 终["reject_refresh"] is True
    assert 终["cutover_fp"] not in ("", "stale-fp")
    assert 终["archive_count"] >= 1

    # 指纹已锁，切流追加回刷必须被拒。
    from app.services import reclwrap_cutover

    拒绝 = reclwrap_cutover.append_cutover(1, "回刷旧轨")
    assert 拒绝["rejected"] is True
