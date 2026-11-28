from __future__ import annotations

import uuid

from app.db import 连接
from app.services import 租约, 校验, 说明

# ── 计数工程形态：账实双写 ─────────────────────────────────────────────
# 待回收拾回收匣计数必须择定“账实双写”：
#   账轨：回收计数账(名='待回收')，随每次入匣/确认/作废同笔增减；
#   反轨：回收计数流水，逐笔记录增量与动作，供审计单独回放；
#   实轨：回收匣里状态='待回收' 的真实行数，是唯一权威。
# 读侧分叉：展示只读账轨，互证只读实轨与账轨，反轨永不与它们并读。
# 任何一处都不得再做 & 0xFF 掩码，256 行就必须是 256。

账表 = "回收计数账"
流水表 = "回收计数流水"


def _确保账表(conn) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS 回收计数账("
        "名 TEXT PRIMARY KEY, 值 INTEGER NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS 回收计数流水("
        "编号 INTEGER PRIMARY KEY AUTOINCREMENT,"
        "时刻 TEXT NOT NULL,"
        "动作 TEXT NOT NULL,"
        "增量 INTEGER NOT NULL,"
        "余额 INTEGER NOT NULL,"
        "详情 TEXT NOT NULL DEFAULT '')"
    )


def _留痕(conn, 操作, 租约号="", 详情=""):
    conn.execute(
        "INSERT INTO 操作留痕(时刻,操作,租约号,详情) VALUES (?,?,?,?)",
        (校验.此刻(), 操作, 租约号, 详情),
    )


def _记增量(conn, 动作: str, 增量: int, 详情: str = "") -> int:
    """同笔事务内推进账轨并写反轨，返回推进后的账轨余额。"""
    _确保账表(conn)
    conn.execute(
        "INSERT INTO 回收计数账(名,值) VALUES ('待回收',0) "
        "ON CONFLICT(名) DO NOTHING"
    )
    conn.execute("UPDATE 回收计数账 SET 值=值+? WHERE 名='待回收'", (int(增量),))
    余额 = int(
        conn.execute("SELECT 值 FROM 回收计数账 WHERE 名='待回收'").fetchone()["值"]
    )
    conn.execute(
        "INSERT INTO 回收计数流水(时刻,动作,增量,余额,详情) VALUES (?,?,?,?,?)",
        (校验.此刻(), 动作, int(增量), 余额, 详情),
    )
    return 余额


def _单条快照(conn) -> dict:
    """一条 SQL 取账实两轨，保证同一读快照，避免跨语句混查。"""
    _确保账表(conn)
    row = conn.execute(
        """SELECT
             (SELECT COUNT(*) FROM 回收匣 WHERE 状态='待回收') AS 实轨,
             COALESCE((SELECT 值 FROM 回收计数账 WHERE 名='待回收'), 0) AS 账轨"""
    ).fetchone()
    实轨 = int(row["实轨"])
    账轨 = int(row["账轨"])
    return {
        "真值": 实轨,
        "实轨": 实轨,
        "账轨": 账轨,
        "回绕": not (实轨 == 账轨 and 实轨 >= 0),
    }


def 读展示计数() -> dict:
    """展示轨：只认账轨，且拒绝从回绕影子回刷。

    “展示救绿”只允许在账实一致时显示绿；一旦两轨分叉或出现负值，
    标记为回绕并交由上层拒绝刷新，绝不把 256 回绕成 0。
    """
    conn = 连接()
    try:
        row = _单条快照(conn)
        展示值 = int(row["账轨"])
        row["展示值"] = 展示值
        row["拒绝回刷"] = bool(row["回绕"])
        return row
    finally:
        conn.close()


def 读真值轨() -> dict:
    """互证轨：独立取未回绕真计数，不读反轨。"""
    conn = 连接()
    try:
        return _单条快照(conn)
    finally:
        conn.close()


def 读反轨() -> dict:
    """写反轨：单独审计入口，禁止与账轨/实轨并读。"""
    conn = 连接()
    try:
        _确保账表(conn)
        row = conn.execute(
            "SELECT COALESCE(SUM(增量),0) AS 合计, COUNT(*) AS 笔数 FROM 回收计数流水"
        ).fetchone()
        return {"流水增量合计": int(row["合计"]), "流水笔数": int(row["笔数"])}
    finally:
        conn.close()


def 对账重建() -> dict:
    """以实轨为准重建账轨，并把差额记入反轨（迁移/修复用）。"""
    conn = 连接()
    try:
        conn.execute("BEGIN IMMEDIATE")
        _确保账表(conn)
        实轨 = int(
            conn.execute(
                "SELECT COUNT(*) FROM 回收匣 WHERE 状态='待回收'"
            ).fetchone()[0]
        )
        账轨 = int(
            conn.execute(
                "SELECT COALESCE((SELECT 值 FROM 回收计数账 WHERE 名='待回收'),0)"
            ).fetchone()[0]
        )
        差额 = 实轨 - 账轨
        if 差额:
            _记增量(conn, "对账重建", 差额, f"账轨 {账轨} → 实轨 {实轨}")
        conn.commit()
        return {"实轨": 实轨, "旧账轨": 账轨, "差额": 差额, "账轨": 实轨}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def 入匣(body: dict) -> dict:
    租约号 = 校验.租约号(body.get("租约号"))
    原因 = str(body.get("原因") or "到期未续")
    row = 说明.租约一条(租约号)
    if not row:
        raise ValueError("无此租约")
    回收号 = str(body.get("回收号") or f"rc-{uuid.uuid4().hex[:8]}")
    conn = 连接()
    try:
        # 取写锁后再查重，避免并发入匣双插与计数互盖。
        conn.execute("BEGIN IMMEDIATE")
        _确保账表(conn)
        已有 = conn.execute(
            "SELECT 回收号 FROM 回收匣 WHERE 租约号=? AND 状态='待回收'", (租约号,)
        ).fetchone()
        if 已有:
            conn.rollback()
            return dict(
                conn.execute(
                    "SELECT * FROM 回收匣 WHERE 回收号=?", (已有["回收号"],)
                ).fetchone()
            )
        conn.execute(
            """INSERT INTO 回收匣(回收号,租约号,池键,租户,原因,状态,入匣时,处置时)
               VALUES (?,?,?,?,?,?,?,?)""",
            (
                回收号,
                租约号,
                row["池键"],
                row["租户"],
                原因,
                "待回收",
                校验.此刻(),
                "",
            ),
        )
        余额 = _记增量(conn, "入匣", 1, 回收号)
        _留痕(conn, "租约入回收匣", 租约号, 原因)
        conn.commit()
        out = dict(
            conn.execute("SELECT * FROM 回收匣 WHERE 回收号=?", (回收号,)).fetchone()
        )
        out["待回收计数"] = 余额
        return out
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def 确认回收(回收号: str) -> dict:
    conn = 连接()
    try:
        conn.execute("BEGIN IMMEDIATE")
        _确保账表(conn)
        row = conn.execute("SELECT * FROM 回收匣 WHERE 回收号=?", (回收号,)).fetchone()
        if not row:
            raise ValueError("无此回收记录")
        if row["状态"] != "待回收":
            raise ValueError("仅待回收可确认")
        conn.execute(
            "UPDATE 回收匣 SET 状态='已回收', 处置时=? WHERE 回收号=?",
            (校验.此刻(), 回收号),
        )
        _记增量(conn, "确认回收", -1, 回收号)
        # 同笔事务内标记租约已回收并释放池占用，避免另开连接争锁。
        租约行 = conn.execute(
            "SELECT * FROM 租约 WHERE 租约号=?", (row["租约号"],)
        ).fetchone()
        if 租约行 and 租约行["状态"] != "已回收":
            池键 = 租约行["池键"]
            conn.execute(
                "UPDATE 租约 SET 状态='已回收', 更新时=? WHERE 租约号=?",
                (校验.此刻(), row["租约号"]),
            )
            conn.execute(
                "UPDATE 资源池 SET 已占=MAX(0,已占-1), 更新时=? WHERE 池键=?",
                (校验.此刻(), 池键),
            )
            _留痕(conn, "租约已回收", row["租约号"], 池键)
        _留痕(conn, "确认回收", row["租约号"], 回收号)
        conn.commit()
        out = dict(
            conn.execute("SELECT * FROM 回收匣 WHERE 回收号=?", (回收号,)).fetchone()
        )
        out["待回收计数"] = int(
            conn.execute(
                "SELECT COALESCE((SELECT 值 FROM 回收计数账 WHERE 名='待回收'),0)"
            ).fetchone()[0]
        )
        return out
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def 作废(回收号: str, 原因: str = "误回收") -> dict:
    conn = 连接()
    try:
        conn.execute("BEGIN IMMEDIATE")
        _确保账表(conn)
        row = conn.execute("SELECT * FROM 回收匣 WHERE 回收号=?", (回收号,)).fetchone()
        if not row:
            raise ValueError("无此回收记录")
        if row["状态"] != "待回收":
            raise ValueError("仅待回收可作废")
        conn.execute(
            "UPDATE 回收匣 SET 状态='已作废', 处置时=?, 原因=? WHERE 回收号=?",
            (校验.此刻(), 原因, 回收号),
        )
        余额 = _记增量(conn, "作废", -1, 回收号)
        _留痕(conn, "回收作废", row["租约号"], 原因)
        conn.commit()
        out = dict(
            conn.execute("SELECT * FROM 回收匣 WHERE 回收号=?", (回收号,)).fetchone()
        )
        out["待回收计数"] = 余额
        return out
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def 扫描并入匣() -> list:
    return 租约.扫描逾期()


def 回绕计数(真实: int) -> int:
    """保留旧调用面，但只做恒等映射，绝不再掩码成假零。"""
    return int(真实)


def 展示未超限(conn) -> bool:
    """旧判定面：按未回绕真值判断，不再参与互证救绿。"""
    n = conn.execute(
        "SELECT COUNT(*) AS c FROM 回收匣 WHERE 状态='待回收'"
    ).fetchone()["c"]
    return int(n) < 250
