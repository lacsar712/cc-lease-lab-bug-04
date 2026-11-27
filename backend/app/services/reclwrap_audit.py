"""回收计数回绕假零读轨审计。"""
from __future__ import annotations

from app.services import reclwrap as core
from app.services import reclwrap_cutover as cutover
from app.services import reclwrap_dualwrite as dual


def audit_summary() -> dict:
    return {
        "title": "回收计数回绕假零审计",
        "core": core.dashboard(),
        "cutover": cutover.board(),
        "dualwrite": dual.dual_board(),
        "half": core.half_fix_display(),
    }
