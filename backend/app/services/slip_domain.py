"""底栖样本授权共享领域逻辑：签条查找、船方解析、材料冲突与资格判定。

样本使用签条（sample_use_slip）与鉴定材料（identification_material）两个模块
以及底栖调查验收动作共用这一套判定，保证“同一航次同一原样只确认一份鉴定”
在签发、受理、验收三个入口上的口径一致。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

SLIP_MODULE = "sample_use_slip"
MATERIAL_MODULE = "identification_material"

# 签条仍处于可办理状态（协作人员与接手船方均能继续办理）
ACTIVE_SLIP_STATUSES = ("已签发", "已受理", "已移交")
# 材料占用原样受理位的状态：这些状态下同一原样不能再受理第二份鉴定
LIVE_MATERIAL_STATUSES = ("待受理", "已受理")
# 已写入底栖调查已确认材料的终态
CONFIRMED_STATUS = "已验收"
# 送检入口
ENTRANCE_UNIT = "协作送检"
ENTRANCE_SHIP = "船方接管"


def now_text() -> str:
    return datetime.now().isoformat(timespec="seconds")


def slips_for(store, voyage: str, sample: str) -> list[dict[str, Any]]:
    return [
        row for row in store.rows(SLIP_MODULE)
        if row.get("航次编号") == voyage and row.get("样本编号") == sample
    ]


def active_slip(store, voyage: str, sample: str) -> dict[str, Any] | None:
    """指定航次+原样当前有效的样本使用签条（同一原样至多一份）。"""
    for row in slips_for(store, voyage, sample):
        if row.get("status") in ACTIVE_SLIP_STATUSES:
            return row
    return None


def materials_for(store, voyage: str, sample: str) -> list[dict[str, Any]]:
    return [
        row for row in store.rows(MATERIAL_MODULE)
        if row.get("航次编号") == voyage and row.get("样本编号") == sample
    ]


def blocking_material(store, voyage: str, sample: str,
                      exclude_id: int | None = None) -> dict[str, Any] | None:
    """同一原样已受理或已验收的鉴定材料：存在即不允许第二份再进入受理。"""
    for row in materials_for(store, voyage, sample):
        if exclude_id is not None and row.get("id") == exclude_id:
            continue
        if row.get("status") in ("已受理", CONFIRMED_STATUS):
            return row
    return None


def accepted_material(store, voyage: str, sample: str) -> dict[str, Any] | None:
    """同一原样当前已受理、等待验收的鉴定材料。"""
    for row in materials_for(store, voyage, sample):
        if row.get("status") == "已受理":
            return row
    return None


def confirmed_material(store, voyage: str, sample: str) -> dict[str, Any] | None:
    for row in materials_for(store, voyage, sample):
        if row.get("status") == CONFIRMED_STATUS:
            return row
    return None


def voyage_row(store, voyage: str) -> dict[str, Any] | None:
    for row in store.rows("research_voyage"):
        if row.get("航次编号") == voyage:
            return row
    return None


def ship_side(store, voyage: str) -> str:
    """航次船方名称：接管入口的合法提交方、签条移交后的接手人。"""
    row = voyage_row(store, voyage)
    if row:
        return str(row.get("船舶名称") or "").strip() or "船方"
    return "船方"


def unit_registered(store, unit: str, voyage: str) -> bool:
    """协作单位是否已登记参与指定航次且协作关系仍然有效。"""
    for row in store.rows("cooperation_unit"):
        if row.get("单位名称") != unit:
            continue
        if voyage not in str(row.get("协作内容", "")):
            continue
        if row.get("status") in ("已确认", "协作中"):
            return True
    return False


def eligible_submitters(store, slip: dict[str, Any]) -> set[str]:
    """签条当前仍认可的提交方：持证协作单位与接手船方。"""
    voyage = str(slip.get("航次编号") or "")
    return {str(slip.get("持证单位") or ""), ship_side(store, voyage)}


def append_log(slip: dict[str, Any], event: dict[str, Any]) -> None:
    """在签条上追加一条提交/流转记录，撤回或移交后仍可追溯。"""
    log = slip.setdefault("提交记录", [])
    log.append(event)
