"""协作单位领域服务：链接调查航次和各项调查工作。

新增合作终止手续：协作中可发起终止（终止手续在办期间既有签条与已受理
鉴定仍然有效），办结后该单位持有的有效签条一律终止、在办鉴定材料退回，
协作样本不再具有可核对的鉴定使用权。
"""
from __future__ import annotations

from typing import Any

from app.services import slip_domain
from app.services.base import BaseModuleService
from app.store import store


class CooperationUnitService(BaseModuleService):
    MODULE = "cooperation_unit"
    ENTITY = "协作档案"
    OPERATION_TERM = "确认协作"
    ACTION_HOLD = None
    LIST_FIELDS = ["单位名称", "协作内容", "协作周期", "联系人", "联系方式", "登记人", "协作状态", "备注说明"]
    REQUIRED_FIELDS = ["单位名称", "协作内容", "协作周期"]
    STATUS_ORDER = ["待确认", "已确认", "协作中", "终止手续中", "已结束"]
    ACTION_RULES = {"确认协作": "已确认", "启动协作": "协作中",
                    "发起终止": "终止手续中", "结束协作": "已结束"}
    NEGATIVE_ACTIONS = []
    WRITE_MODULES = ("cooperation_unit", slip_domain.SLIP_MODULE,
                     slip_domain.MATERIAL_MODULE)

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20):
        items, total = super().list_entries(filters=filters, keyword=keyword, status=status, page=page, size=size)
        for item in items:
            content = item.get("协作内容", "")
            voyages = [r for r in store.rows("research_voyage")
                       if content in r.get("备注说明", "") or content in r.get("调查目标", "")]
            item["_link_voyages"] = len(voyages)
            item["_voyages_active"] = len([v for v in voyages if v.get("status") == "执行中"])
            unit = item.get("单位名称", "")
            slips = [s for s in store.rows(slip_domain.SLIP_MODULE)
                     if s.get("持证单位") == unit]
            item["_link_slips"] = len([
                s for s in slips if s.get("status") in slip_domain.ACTIVE_SLIP_STATUSES])
        return items, total

    def _run_action(self, entry_id: int, action: str):
        if action != "发起终止":
            return super()._run_action(entry_id, action)
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if entry.get("status") != "协作中":
            return None, f"协作状态为{entry.get('status')}，不能发起终止手续"
        entry["status"] = "终止手续中"
        entry["pending"] = True
        entry["abnormal"] = False
        return entry, "合作终止手续已发起，在办期间既有签条与已受理鉴定仍然有效"

    def _on_status_change(self, entry_id: int, action: str, target: str) -> None:
        if target != "已结束":
            return
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return
        unit = entry.get("单位名称", "")
        # 协作终止办结：该单位的有效签条一律终止，在办鉴定材料退回
        for slip in store.rows(slip_domain.SLIP_MODULE):
            if slip.get("持证单位") != unit:
                continue
            if slip.get("status") not in slip_domain.ACTIVE_SLIP_STATUSES:
                continue
            slip["status"] = "已终止"
            slip["pending"] = False
            slip["abnormal"] = True
            slip_domain.append_log(slip, {
                "事件": "终止签条", "原因": "合作终止办结",
                "时间": slip_domain.now_text()})
            for material in slip_domain.materials_for(
                    store, str(slip.get("航次编号") or ""),
                    str(slip.get("样本编号") or "")):
                if material.get("status") in slip_domain.LIVE_MATERIAL_STATUSES:
                    material["status"] = "已退回"
                    material["pending"] = False
                    material["abnormal"] = True
