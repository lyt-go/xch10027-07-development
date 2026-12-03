"""样本使用签条领域服务：底栖样本鉴定授权的签发、移交、撤回与终止。

签条只适用于指定航次和指定原样：签发时校验航次存在、持证单位已登记参与
该航次，且同一原样同一时刻只有一份有效签条。受理/验收状态由鉴定材料与
底栖调查验收动作联动推进；被撤回或移交的签条保留实际提交方、接手人和
鉴定原件收取时间，随时可查。
"""
from __future__ import annotations

from typing import Any

from app.services import slip_domain
from app.services.base import BaseModuleService
from app.store import store


class SampleUseSlipService(BaseModuleService):
    MODULE = "sample_use_slip"
    ENTITY = "样本使用签条"
    OPERATION_TERM = "签发签条"
    LIST_FIELDS = ["签条编号", "航次编号", "样本编号", "持证单位", "验收受理号",
                   "实际提交方", "接手人", "收取时间", "备注说明"]
    REQUIRED_FIELDS = ["签条编号", "航次编号", "样本编号", "持证单位"]
    STATUS_ORDER = ["已签发", "已受理", "已移交", "已验收", "已撤回", "已终止"]
    ACTION_RULES = {"移交船方": "已移交", "撤回签条": "已撤回", "终止签条": "已终止"}
    NEGATIVE_ACTIONS = ["撤回签条", "终止签条"]
    WRITE_MODULES = (slip_domain.SLIP_MODULE, slip_domain.MATERIAL_MODULE)

    def _create_entry(self, values: dict[str, Any]):
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, [f"缺少必填字段：{'、'.join(missing)}"]
        voyage = str(values.get("航次编号")).strip()
        sample = str(values.get("样本编号")).strip()
        unit = str(values.get("持证单位")).strip()
        if slip_domain.voyage_row(store, voyage) is None:
            return None, [f"航次 {voyage} 不存在，不能签发样本使用签条"]
        if not slip_domain.unit_registered(store, unit, voyage):
            return None, [f"{unit} 未登记参与航次 {voyage}，不能为其签发样本使用签条"]
        if slip_domain.active_slip(store, voyage, sample) is not None:
            return None, [
                f"航次 {voyage} 的原样 {sample} 已存在有效签条，同一原样不能重复签发"]
        entry, problems = super()._create_entry(values)
        if entry is not None:
            entry["提交记录"] = [{
                "事件": "签发签条", "持证单位": unit,
                "时间": slip_domain.now_text(),
            }]
        return entry, problems

    def _run_action(self, entry_id: int, action: str):
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        handler = {
            "移交船方": self._transfer_to_ship,
            "撤回签条": self._withdraw,
            "终止签条": self._terminate,
        }.get(action)
        if handler is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        return handler(entry)

    def _transfer_to_ship(self, entry: dict[str, Any]):
        if entry.get("status") == "已移交":
            return entry, "签条已移交船方（重复请求已合并）"
        if entry.get("status") not in ("已签发", "已受理"):
            return None, f"签条当前状态为{entry.get('status')}，不能移交"
        ship = slip_domain.ship_side(store, str(entry.get("航次编号") or ""))
        entry["接手人"] = ship
        entry["status"] = "已移交"
        entry["pending"] = True
        entry["abnormal"] = False
        slip_domain.append_log(entry, {
            "事件": "移交船方", "接手人": ship, "时间": slip_domain.now_text()})
        return entry, (f"签条已移交船方（接手人：{ship}），实际提交方与"
                       f"鉴定原件收取时间保留可查")

    def _withdraw(self, entry: dict[str, Any]):
        if entry.get("status") == "已撤回":
            return entry, "签条已撤回（重复请求已合并）"
        if entry.get("status") not in slip_domain.ACTIVE_SLIP_STATUSES:
            return None, f"签条当前状态为{entry.get('status')}，不能撤回"
        entry["status"] = "已撤回"
        entry["pending"] = False
        entry["abnormal"] = True
        withdrawn = self._close_live_materials(entry, "已撤回")
        slip_domain.append_log(entry, {
            "事件": "撤回签条", "时间": slip_domain.now_text()})
        return entry, (f"签条已撤回，{withdrawn} 份在办鉴定材料一并撤回；"
                       f"实际提交方与收取时间仍可查询")

    def _terminate(self, entry: dict[str, Any]):
        if entry.get("status") == "已终止":
            return entry, "签条已终止（重复请求已合并）"
        if entry.get("status") not in slip_domain.ACTIVE_SLIP_STATUSES:
            return None, f"签条当前状态为{entry.get('status')}，不能终止"
        entry["status"] = "已终止"
        entry["pending"] = False
        entry["abnormal"] = True
        closed = self._close_live_materials(entry, "已退回")
        slip_domain.append_log(entry, {
            "事件": "终止签条", "时间": slip_domain.now_text()})
        return entry, f"签条已终止，{closed} 份在办鉴定材料已退回"

    def _close_live_materials(self, entry: dict[str, Any], target: str) -> int:
        """签条失效时联动处理同一原样的在办材料，返回处理份数。"""
        count = 0
        for material in slip_domain.materials_for(
                store, str(entry.get("航次编号") or ""), str(entry.get("样本编号") or "")):
            if material.get("status") in slip_domain.LIVE_MATERIAL_STATUSES:
                material["status"] = target
                material["pending"] = False
                material["abnormal"] = True
                count += 1
        return count

    def _on_status_change(self, entry_id: int, action: str, target: str) -> None:
        entry = store.find(self.MODULE, entry_id)
        if entry is not None:
            entry["pending"] = entry.get("status") in slip_domain.ACTIVE_SLIP_STATUSES
