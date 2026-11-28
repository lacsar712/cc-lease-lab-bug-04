import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT.parent / "fixtures"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("数据目录", tempfile.mkdtemp())
os.environ.setdefault("夹具目录", str(FIXTURES))
os.environ.setdefault("会话密钥", "test-lease-key")

import pytest  # noqa: E402


@pytest.fixture()
def 隔离库(monkeypatch):
    """每个用例一套独立 SQLite 库，避免计数跨用例串味。"""
    from app import db, seed

    目录 = Path(tempfile.mkdtemp())
    monkeypatch.setattr(db, "数据目录", 目录)
    monkeypatch.setattr(db, "库路径", 目录 / "租约台.db")
    seed.初始化库()
    return 目录


def 批量堆匣(n: int) -> list[str]:
    """用夹具键一次性堆 n 行待回收，模拟库里早就存在的大量积压。

    直接走 SQL 批量写入只为把夹具铺快；账实双轨按同一笔事务落账，
    读侧仍只经公开服务读取。
    """
    from app.db import 连接

    数据 = json.loads((FIXTURES / "回绕堆匣样例.json").read_text(encoding="utf-8"))
    租约们 = 数据["租约"][:n]
    conn = 连接()
    try:
        conn.execute("BEGIN IMMEDIATE")
        # 清掉播种的一条待回收，使匣内待回收精确等于 n。
        conn.execute("DELETE FROM 回收匣")
        conn.execute(
            """INSERT INTO 资源池(池键,名称,容量,已占,启用,说明,更新时)
               VALUES ('pool-wrap','回绕复现池',?,?,1,'夹具堆匣','2026-01-01T00:00:00Z')
               ON CONFLICT(池键) DO UPDATE SET 容量=excluded.容量""",
            (max(1000, n + 20), n),
        )
        for item in 租约们:
            conn.execute(
                """INSERT OR IGNORE INTO 租约
                   (租约号,池键,租户,状态,申领时,生效时,到期时刻,续约次数,更新时)
                   VALUES (?,?,?,'生效中','2026-01-01T00:00:00Z','2026-01-01T00:00:00Z',
                           '2020-01-01T00:00:00Z',0,'2026-01-01T00:00:00Z')""",
                (item["租约号"], item["池键"], item["租户"]),
            )
            conn.execute(
                """INSERT INTO 回收匣(回收号,租约号,池键,租户,原因,状态,入匣时,处置时)
                   VALUES (?,?,?,?,?, '待回收','2026-01-01T00:00:00Z','')""",
                (
                    f"rc-wrap-{item['租约号']}",
                    item["租约号"],
                    item["池键"],
                    item["租户"],
                    "夹具堆匣",
                ),
            )
        # 账实双写：夹具代表“库里早有 n 行积压”，账轨按同一库存落账。
        conn.execute(
            "CREATE TABLE IF NOT EXISTS 回收计数账("
            "名 TEXT PRIMARY KEY, 值 INTEGER NOT NULL)"
        )
        conn.execute(
            "INSERT INTO 回收计数账(名,值) VALUES ('待回收',?) "
            "ON CONFLICT(名) DO UPDATE SET 值=excluded.值",
            (n,),
        )
        # 把各池已占对齐到真实占用，保证互证基线无差异。
        conn.execute(
            """UPDATE 资源池 SET 已占 = (
                 SELECT COUNT(*) FROM 租约 l
                 WHERE l.池键=资源池.池键 AND l.状态 IN ('生效中','已续约','待生效'))"""
        )
        conn.commit()
    finally:
        conn.close()
    return [item["租约号"] for item in 租约们]


@pytest.fixture()
def 堆匣(隔离库):
    def _make(n: int = 256) -> list[str]:
        return 批量堆匣(n)

    return _make
