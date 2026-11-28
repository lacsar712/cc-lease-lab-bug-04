"""失败测乙：互证按假零误判已清，次红落下。"""
from __future__ import annotations


def test_互证不得按假零误判已清(堆匣):
    堆匣(256)

    from app.db import 连接
    from app.services import 互证, 回收

    # 制造一处真实差异：池已占与租约台账对不上。
    conn = 连接()
    try:
        conn.execute("UPDATE 资源池 SET 已占 = 已占 + 3 WHERE 池键='pool-wrap'")
        conn.commit()
    finally:
        conn.close()

    报告 = 互证.跑一次()

    # 互证须读未回绕真计数，不得被 &0xFF 的假零盖住。
    assert 报告["待回收数"] == 256
    assert 报告["是否全部对齐"] is False, "按假零误判已清"
    assert "租账互证通过" != 报告["结论"]

    # 互证读轨与展示读轨分列：互证只认真值轨，且两轨一致。
    真值 = 回收.读真值轨()
    assert 真值["真值"] == 256
    assert 真值["账轨"] == 真值["实轨"] == 256
    assert 真值["回绕"] is False

    # 差异摘要必须落库，不能静默成功。
    assert 报告["差异摘要"]
