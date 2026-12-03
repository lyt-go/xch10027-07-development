"""底栖生物调查领域服务：链接浮游生物、沉积物和生物多样性评估。

新增底栖样本授权办理：调查记录登记航次编号与样本编号后，可在详情页执行
“验收鉴定”。服务端核验样本使用签条（指定航次+指定原样、授权单位或接手
船方），把唯一一份已受理鉴定写入已确认材料；同号样品的其他单位记录不能
凭该签条验收。
"""
from __future__ import annotations

from typing import Any

from app.services import slip_domain
from app.services.base import BaseModuleService
from app.services.cross_module import CrossModule
from app.store import store


class BenthosSurveyService(BaseModuleService):
    MODULE = "benthos_survey"
    ENTITY = "底栖生物记录"
    OPERATION_TERM = "开始调查"
    ACTION_HOLD = None
    LIST_FIELDS = ["调查站点", "底质类型", "采样工具", "物种组成", "生物量", "调查人",
                   "调查日期", "航次编号", "样本编号", "登记单位", "确认受理号",
                   "确认提交方", "备注说明"]
    REQUIRED_FIELDS = ["调查站点", "底质类型", "采样工具"]
    STATUS_ORDER = ["待调查", "已调查", "已鉴定", "已分析"]
    ACTION_RULES = {"开始调查": "已调查", "提交报告": "已鉴定", "鉴定分析": "已分析",
                    "验收鉴定": "已鉴定"}
    NEGATIVE_ACTIONS = []
    WRITE_MODULES = ("benthos_survey", slip_domain.SLIP_MODULE,
                     slip_domain.MATERIAL_MODULE)

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20):
        items, total = super().list_entries(filters=filters, keyword=keyword, status=status, page=page, size=size)
        for item in items:
            self._enrich(item)
        return items, total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        entry = super().get_entry(entry_id)
        if entry is not None:
            self._enrich(entry)
        return entry

    def _enrich(self, item: dict[str, Any]) -> None:
        site = item.get("调查站点", "")
        plankton = CrossModule.plankton_by_station(store, site)
        sediment = CrossModule.sediment_by_station(store, site)
        habitat = CrossModule.habitat_maps(store, site)
        item["_link_plankton"] = len(plankton)
        item["_link_sediment"] = len(sediment)
        item["_link_habitat"] = len(habitat)
        voyage = str(item.get("航次编号") or "").strip()
        sample = str(item.get("样本编号") or "").strip()
        if not voyage or not sample:
            return
        slip = slip_domain.active_slip(store, voyage, sample)
        slips = slip_domain.slips_for(store, voyage, sample)
        if slip is not None:
            item["_link_签条"] = f"{slip.get('签条编号')}（{slip.get('status')}）"
        elif slips:
            latest = slips[-1]
            item["_link_签条"] = f"{latest.get('签条编号')}（{latest.get('status')}）"
        else:
            item["_link_签条"] = "无"
        accepted = slip_domain.accepted_material(store, voyage, sample)
        item["_link_可验收"] = (
            f"{accepted.get('验收受理号')}（{accepted.get('提交单位')}）"
            if accepted else "无")
        item["_link_已确认"] = item.get("确认受理号") or "未确认"

    def _run_action(self, entry_id: int, action: str):
        if action != "验收鉴定":
            return super()._run_action(entry_id, action)
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if entry.get("确认受理号"):
            return entry, (f"该样本已确认鉴定材料（受理号 {entry.get('确认受理号')}），"
                           f"重复验收已忽略")
        voyage = str(entry.get("航次编号") or "").strip()
        sample = str(entry.get("样本编号") or "").strip()
        if not voyage or not sample:
            return None, "该记录缺少航次编号或样本编号，无法核验样本使用签条"
        slip = slip_domain.active_slip(store, voyage, sample)
        if slip is None:
            return None, (f"航次 {voyage} 的原样 {sample} 无有效样本使用签条，"
                          f"不能验收")
        unit = str(entry.get("登记单位") or "").strip()
        if unit and unit not in slip_domain.eligible_submitters(store, slip):
            return None, (
                f"该记录登记单位为 {unit}，签条 {slip.get('签条编号')} 仅适用于"
                f"航次 {voyage} 原样 {sample} 的授权单位 {slip.get('持证单位')}，"
                f"同号样品不能凭它验收")
        material = slip_domain.accepted_material(store, voyage, sample)
        if material is None:
            confirmed = slip_domain.confirmed_material(store, voyage, sample)
            if confirmed is not None:
                return None, (f"原样 {sample} 的鉴定已验收（受理号 "
                              f"{confirmed.get('验收受理号')}），同一原样不能重复确认")
            return None, f"原样 {sample} 暂无已受理的鉴定材料，不能验收"
        material["status"] = slip_domain.CONFIRMED_STATUS
        material["pending"] = False
        slip["status"] = "已验收"
        slip["pending"] = False
        slip_domain.append_log(slip, {
            "事件": "验收", "材料编号": material.get("材料编号"),
            "受理号": material.get("验收受理号"), "时间": slip_domain.now_text()})
        entry["确认受理号"] = material.get("验收受理号")
        entry["确认提交方"] = material.get("提交单位")
        entry["status"] = "已鉴定"
        entry["pending"] = True
        return entry, (f"鉴定 {material.get('验收受理号')}（提交方 "
                       f"{material.get('提交单位')}）已验收，写入底栖调查已确认材料")
