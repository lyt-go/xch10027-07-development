"""鉴定材料领域服务：协作方与接管船方送检的底栖样本鉴定材料。

送检时服务端核验样本使用签条：签条只适用于指定航次和指定原样，无签条或
提交方不在授权范围内的材料登记即退回；受理时再次核验签条仍有效，且同一
原样已有受理/验收材料时拒绝第二份（冲突）。断线重发按同一单位同一原样
合并，重复受理返回原验收受理号，保证只有一份鉴定能写入已确认材料。
"""
from __future__ import annotations

from typing import Any

from app.services import slip_domain
from app.services.base import BaseModuleService
from app.store import store


class IdentificationMaterialService(BaseModuleService):
    MODULE = "identification_material"
    ENTITY = "鉴定材料"
    OPERATION_TERM = "受理鉴定"
    LIST_FIELDS = ["材料编号", "航次编号", "样本编号", "提交单位", "提交入口",
                   "验收受理号", "收取时间", "备注说明"]
    REQUIRED_FIELDS = ["材料编号", "航次编号", "样本编号", "提交单位", "提交入口"]
    STATUS_ORDER = ["待受理", "已受理", "已验收", "已退回", "已撤回"]
    ACTION_RULES = {"受理鉴定": "已受理", "退回材料": "已退回", "撤回材料": "已撤回"}
    NEGATIVE_ACTIONS = ["退回材料", "撤回材料"]
    WRITE_MODULES = (slip_domain.MATERIAL_MODULE, slip_domain.SLIP_MODULE)

    def _create_entry(self, values: dict[str, Any]):
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, [f"缺少必填字段：{'、'.join(missing)}"]
        voyage = str(values.get("航次编号")).strip()
        sample = str(values.get("样本编号")).strip()
        unit = str(values.get("提交单位")).strip()
        entrance = str(values.get("提交入口")).strip()
        # 断线重发：同一单位对同一原样的在办/已确认材料直接返回原记录
        for row in slip_domain.materials_for(store, voyage, sample):
            if (row.get("提交单位") == unit
                    and row.get("status") in (*slip_domain.LIVE_MATERIAL_STATUSES,
                                              slip_domain.CONFIRMED_STATUS)):
                return row, []
        rows = store.rows(self.MODULE)
        entry: dict[str, Any] = {
            "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["收取时间"] = slip_domain.now_text()
        entry["验收受理号"] = ""
        slip = slip_domain.active_slip(store, voyage, sample)
        reject = self._check_submission(slip, voyage, sample, unit, entrance)
        if reject:
            entry["status"] = "已退回"
            entry["pending"] = False
            entry["abnormal"] = True
            note = f"【退回】{reject}"
            entry["备注说明"] = f"{entry.get('备注说明') or ''} {note}".strip()
        else:
            entry["status"] = "待受理"
            entry["pending"] = True
            entry["abnormal"] = False
            slip_domain.append_log(slip, {
                "事件": "送检", "材料编号": entry.get("材料编号"), "提交方": unit,
                "入口": entrance, "时间": entry["收取时间"]})
        rows.append(entry)
        return entry, []

    @staticmethod
    def _check_submission(slip: dict[str, Any] | None, voyage: str, sample: str,
                          unit: str, entrance: str) -> str | None:
        """送检资格：签条存在且有效，提交方在签条授权范围内。"""
        if entrance not in (slip_domain.ENTRANCE_UNIT, slip_domain.ENTRANCE_SHIP):
            return "提交入口须为协作送检或船方接管"
        if slip is None:
            return f"航次 {voyage} 的原样 {sample} 无有效样本使用签条，不能提交鉴定"
        if entrance == slip_domain.ENTRANCE_UNIT and unit != slip.get("持证单位"):
            return (f"签条 {slip.get('签条编号')} 仅授权 {slip.get('持证单位')} "
                    f"在航次 {voyage} 对原样 {sample} 提交鉴定，同号样品不能使用")
        if entrance == slip_domain.ENTRANCE_SHIP and unit != slip_domain.ship_side(store, voyage):
            return f"接管入口仅航次 {voyage} 船方可提交鉴定"
        return None

    def _run_action(self, entry_id: int, action: str):
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        handler = {
            "受理鉴定": self._accept,
            "退回材料": self._reject,
            "撤回材料": self._withdraw,
        }.get(action)
        if handler is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        return handler(entry)

    def _accept(self, entry: dict[str, Any]):
        if entry.get("status") == "已受理":
            return entry, (f"鉴定材料已受理，验收受理号 {entry.get('验收受理号')}"
                           f"（重复请求已合并）")
        if entry.get("status") != "待受理":
            return None, f"鉴定材料当前状态为{entry.get('status')}，不能受理"
        voyage = str(entry.get("航次编号") or "")
        sample = str(entry.get("样本编号") or "")
        unit = str(entry.get("提交单位") or "")
        slip = slip_domain.active_slip(store, voyage, sample)
        if slip is None:
            return None, (f"航次 {voyage} 的原样 {sample} 无有效样本使用签条，"
                          f"不能受理")
        if unit not in slip_domain.eligible_submitters(store, slip):
            return None, (f"提交单位 {unit} 不在签条 {slip.get('签条编号')} 的"
                          f"授权范围内，不能受理")
        blocking = slip_domain.blocking_material(store, voyage, sample,
                                                 exclude_id=int(entry["id"]))
        if blocking is not None:
            return None, (
                f"原样 {sample} 已存在{blocking.get('status')}的鉴定"
                f"（受理号 {blocking.get('验收受理号')}，提交方 {blocking.get('提交单位')}），"
                f"同一原样只能确认一份鉴定，本次受理与之冲突")
        entry["验收受理号"] = f"YSL-{voyage}-{sample}-{entry['id']}"
        entry["status"] = "已受理"
        entry["pending"] = True
        entry["abnormal"] = False
        if slip.get("status") == "已签发":
            slip["status"] = "已受理"
        slip["实际提交方"] = unit
        slip["收取时间"] = entry.get("收取时间")
        slip["验收受理号"] = entry["验收受理号"]
        slip_domain.append_log(slip, {
            "事件": "受理", "材料编号": entry.get("材料编号"), "提交方": unit,
            "受理号": entry["验收受理号"], "时间": slip_domain.now_text()})
        return entry, f"鉴定材料已受理，验收受理号 {entry['验收受理号']}"

    def _reject(self, entry: dict[str, Any]):
        if entry.get("status") == "已退回":
            return entry, "鉴定材料已退回（重复请求已合并）"
        if entry.get("status") != "待受理":
            return None, f"鉴定材料当前状态为{entry.get('status')}，不能退回"
        entry["status"] = "已退回"
        entry["pending"] = False
        entry["abnormal"] = True
        return entry, "鉴定材料已退回"

    def _withdraw(self, entry: dict[str, Any]):
        if entry.get("status") == "已撤回":
            return entry, "鉴定材料已撤回（重复请求已合并）"
        if entry.get("status") not in slip_domain.LIVE_MATERIAL_STATUSES:
            return None, f"鉴定材料当前状态为{entry.get('status')}，不能撤回"
        entry["status"] = "已撤回"
        entry["pending"] = False
        entry["abnormal"] = True
        slip = slip_domain.active_slip(
            store, str(entry.get("航次编号") or ""), str(entry.get("样本编号") or ""))
        if slip is not None:
            slip_domain.append_log(slip, {
                "事件": "撤回材料", "材料编号": entry.get("材料编号"),
                "提交方": entry.get("提交单位"), "时间": slip_domain.now_text()})
        return entry, "鉴定材料已撤回，原样受理位已释放"

    def _on_status_change(self, entry_id: int, action: str, target: str) -> None:
        entry = store.find(self.MODULE, entry_id)
        if entry is not None:
            entry["pending"] = entry.get("status") in slip_domain.LIVE_MATERIAL_STATUSES
