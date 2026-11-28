"""争用失败测：入匣与计数并打回绕互盖，匣计数争用支见红。"""
from __future__ import annotations

import threading


def _匣快照() -> dict:
    """只经公开列表接口取一次快照：展示计数与待回收行数来自同一响应。"""
    from app.services import 说明

    行 = 说明.回收列表()
    待回收 = [r for r in 行 if r.get("状态") == "待回收"]
    展示 = {int(r["待回收计数"]) for r in 待回收 if r.get("待回收计数") is not None}
    return {"行数": len(待回收), "展示": 展示}


def test_入匣与计数争用不得互盖(堆匣):
    堆匣(250)

    from app.services import 回收, 租约

    # 另备 12 条未入匣租约，交给并发写手。
    for i in range(12):
        租约.申领(
            {
                "池键": "pool-wrap",
                "租户": "race-team",
                "租期分钟": 60,
                "立即生效": True,
                "租约号": f"ls-race-{i:02d}",
            }
        )

    写错: list[str] = []
    读错: list[str] = []
    观测: list[dict] = []
    停 = threading.Event()

    def 写手(i: int) -> None:
        try:
            回收.入匣({"租约号": f"ls-race-{i:02d}", "原因": "争用入匣"})
        except Exception as e:  # noqa: BLE001
            写错.append(f"{i}:{type(e).__name__}:{e}")

    def 读手() -> None:
        while not 停.is_set():
            try:
                快照 = _匣快照()
            except Exception as e:  # noqa: BLE001
                读错.append(f"{type(e).__name__}:{e}")
                return
            观测.append(快照)
            if len(快照["展示"]) != 1:
                读错.append(f"同一匣内展示计数不一致: {快照}")
                return
            值 = next(iter(快照["展示"]))
            if 值 == 0 or 快照["行数"] == 0:
                读错.append(f"争用中见假零: {快照}")
                return
            # 同一响应内，展示计数必须等于本响应里的待回收行数，不得互盖。
            if 值 != 快照["行数"]:
                读错.append(f"争用中两轨互盖: {快照}")
                return

    读者线程 = threading.Thread(target=读手, name="计数读手")
    读者线程.start()
    写者们 = [threading.Thread(target=写手, args=(i,), name=f"入匣写手{i}") for i in range(12)]
    for t in 写者们:
        t.start()
    for t in 写者们:
        t.join(timeout=30)
    停.set()
    读者线程.join(timeout=10)

    assert not 写错, f"入匣争用失败: {写错}"
    assert not 读错, f"计数争用失败: {读错}"
    assert 观测, "读手未取得任何快照"

    # 收束后账实一致，且永不回绕成假零。
    终 = _匣快照()
    assert 终["行数"] == 262
    assert 终["展示"] == {262}
    assert 回收.回绕计数(262) == 262
