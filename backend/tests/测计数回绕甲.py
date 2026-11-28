"""失败测甲：匣内多行正式计数却写成零，首红落下。"""
from __future__ import annotations


def test_匣内多行不得写成假零(堆匣):
    # 用夹具键堆满 256 行待回收，真实计数正好越过 0xFF 回绕点。
    租约号们 = 堆匣(256)
    assert len(租约号们) == 256

    from app.services import 回收, 说明

    行 = 说明.回收列表()
    待回收 = [r for r in 行 if r["状态"] == "待回收"]
    assert len(待回收) == 256, "匣内应有多行正式计数"

    # 列表与详情行不得把 256 展示成 0。
    展示值 = {r.get("待回收计数") for r in 待回收}
    assert 展示值 == {256}, f"列表/详情行出现假零: {展示值}"
    assert 0 not in 展示值

    # 计数服务必须持有未回绕真值。
    读数 = 回收.读展示计数()
    assert 读数["真值"] == 256
    assert 读数["账轨"] == 256
    assert 读数["实轨"] == 256
    assert 读数["回绕"] is False

    # 回绕函数本身不得再掩码成假零。
    assert 回收.回绕计数(256) == 256
    assert 回收.回绕计数(255) == 255
    assert 回收.回绕计数(257) == 257
