"""底栖样本授权办理端到端验证：复现协作鉴定冲突场景并核对每一条规则。

运行前先启动后端（./run.sh），然后：
    .venv/bin/python tests/verify_sample_slip.py [base_url]

场景对应需求：
  主场景  同航次给甲、乙登记同号样本 be_13，给甲发签条并取得鉴定受理号，
          同时发出合作终止手续和船方接管鉴定，乙再按旧样号送一份，
          最后从底栖调查确认哪份鉴定实际能用于验收。
  场景A   断线重发与撤回：同一原样仍只有一份鉴定可写入已确认材料。
  场景B   被撤回或移交的签条都能查出实际提交方、接手人和鉴定原件收取时间。
  场景C   合作终止办结后，协作单位持有的有效签条一律终止。
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
import urllib.error

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"

FAILURES: list[str] = []


def call(method: str, path: str, payload: dict | None = None) -> dict:
    req = urllib.request.Request(
        BASE + path,
        method=method,
        data=json.dumps(payload).encode("utf-8") if payload is not None else None,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:  # noqa: PERF203
        body = exc.read().decode("utf-8")
        raise AssertionError(f"{method} {path} -> {exc.code}: {body}")


def create(module: str, values: dict) -> dict:
    return call("POST", f"/api/{module}", {"values": values})


def action(module: str, entry_id: int, act: str) -> dict:
    return call("POST", f"/api/{module}/{entry_id}/actions", {"action": act})


def get(module: str, entry_id: int) -> dict:
    return call("GET", f"/api/{module}/{entry_id}")


def check(name: str, condition: bool, detail: str = "") -> None:
    mark = "PASS" if condition else "FAIL"
    print(f"  [{mark}] {name}" + (f" —— {detail}" if detail else ""))
    if not condition:
        FAILURES.append(name)


def main() -> int:
    stamp = int(time.time()) % 100000
    voyage = f"RESE-T{stamp}"
    ship = f"远洋{stamp % 100}号"
    unit_a = f"甲蓝海协作所{stamp}"
    unit_b = f"乙静海协作站{stamp}"

    print(f"航次 {voyage} / 船方 {ship} / 甲 {unit_a} / 乙 {unit_b}")

    # ── 准备：航次、协作单位登记参与航次 ─────────────────────
    print("准备：登记航次与甲、乙两家协作单位")
    v = create("research_voyage", {
        "航次编号": voyage, "调查海域": "黄海北部", "起止日期": "2026-12-01至12-20",
        "调查目标": "底栖样本授权办理验证", "参与人员": "杨底栖", "船舶名称": ship,
        "航次状态": "策划中", "备注说明": "签条验收场景"})
    check("航次登记", v["ok"])
    vid = v["entry"]["id"]
    action("research_voyage", vid, "确认出航")
    action("research_voyage", vid, "开始执行")

    ids = {}
    for key, unit in (("a", unit_a), ("b", unit_b)):
        r = create("cooperation_unit", {
            "单位名称": unit, "协作内容": f"航次 {voyage} 底栖样本鉴定协作",
            "协作周期": "2026", "联系人": "测试员", "联系方式": "138",
            "登记人": "船方", "协作状态": "待确认", "备注说明": ""})
        check(f"协作单位{key.upper()}登记参与航次", r["ok"])
        ids[key] = r["entry"]["id"]
        action("cooperation_unit", ids[key], "确认协作")
        started = action("cooperation_unit", ids[key], "启动协作")
        check(f"协作单位{key.upper()}进入协作中", started["entry"]["status"] == "协作中")

    # ── 主场景：同航次同号样本 be_13 ─────────────────────────
    print("主场景：同航次给甲、乙登记同号样本 be_13")
    rows = {}
    for key, unit in (("a", unit_a), ("b", unit_b)):
        r = create("benthos_survey", {
            "调查站点": "黄海监测站A1", "底质类型": "泥质粉砂",
            "采样工具": "箱式采样器0.1m²", "物种组成": "多毛类", "生物量": "待测",
            "调查人": "杨底栖", "调查日期": "2026-12-03",
            "航次编号": voyage, "样本编号": "be_13", "登记单位": unit,
            "确认受理号": "", "确认提交方": "", "备注说明": f"{unit}登记的be_13"})
        check(f"底栖原样登记（{unit}）", r["ok"])
        rows[key] = r["entry"]["id"]

    slip = create("sample_use_slip", {
        "签条编号": f"SLIP-T{stamp}-13", "航次编号": voyage, "样本编号": "be_13",
        "持证单位": unit_a, "验收受理号": "", "实际提交方": "", "接手人": "",
        "收取时间": "", "备注说明": "发给甲的be_13鉴定授权"})
    check("给甲签发样本使用签条", slip["ok"], slip.get("message", ""))
    slip_id = slip["entry"]["id"]

    dup = create("sample_use_slip", {
        "签条编号": f"SLIP-T{stamp}-13B", "航次编号": voyage, "样本编号": "be_13",
        "持证单位": unit_a, "验收受理号": "", "实际提交方": "", "接手人": "",
        "收取时间": "", "备注说明": "重复签发"})
    check("同一原样不能重复签发有效签条", not dup["ok"], dup.get("message", ""))

    mat_a = create("identification_material", {
        "材料编号": f"IM-T{stamp}-A1", "航次编号": voyage, "样本编号": "be_13",
        "提交单位": unit_a, "提交入口": "协作送检", "验收受理号": "",
        "收取时间": "", "备注说明": "甲的be_13鉴定"})
    check("甲送交鉴定材料", mat_a["ok"] and mat_a["entry"]["status"] == "待受理")
    mat_a_id = mat_a["entry"]["id"]
    acc = action("identification_material", mat_a_id, "受理鉴定")
    acc_no = acc["entry"].get("验收受理号", "") if acc["entry"] else ""
    check("甲的be_13鉴定取得验收受理号", acc["ok"] and acc_no.startswith("YSL-"),
          acc.get("message", ""))
    slip_now = get("sample_use_slip", slip_id)
    check("签条联动为已受理并记录实际提交方/收取时间",
          slip_now["status"] == "已受理"
          and slip_now.get("实际提交方") == unit_a
          and bool(slip_now.get("收取时间")),
          f"实际提交方={slip_now.get('实际提交方')} 收取时间={slip_now.get('收取时间')}")

    print("主场景：同时发出合作终止手续与船方接管鉴定")
    term = action("cooperation_unit", ids["a"], "发起终止")
    check("甲的合作终止手续发出（尚未办结）",
          term["ok"] and term["entry"]["status"] == "终止手续中")
    transfer = action("sample_use_slip", slip_id, "移交船方")
    check("签条移交船方（接管入口）",
          transfer["ok"] and transfer["entry"]["status"] == "已移交"
          and transfer["entry"].get("接手人") == ship,
          f"接手人={transfer['entry'].get('接手人') if transfer['entry'] else ''}")
    mat_ship = create("identification_material", {
        "材料编号": f"IM-T{stamp}-S1", "航次编号": voyage, "样本编号": "be_13",
        "提交单位": ship, "提交入口": "船方接管", "验收受理号": "",
        "收取时间": "", "备注说明": "船方接管鉴定"})
    check("船方从接管入口送交自己的鉴定",
          mat_ship["ok"] and mat_ship["entry"]["status"] == "待受理")
    mat_ship_id = mat_ship["entry"]["id"]
    acc_ship = action("identification_material", mat_ship_id, "受理鉴定")
    check("船方鉴定与甲的受理冲突，不能成为第二份受理",
          not acc_ship["ok"] and "冲突" in acc_ship["message"],
          acc_ship.get("message", ""))

    mat_b = create("identification_material", {
        "材料编号": f"IM-T{stamp}-B1", "航次编号": voyage, "样本编号": "be_13",
        "提交单位": unit_b, "提交入口": "协作送检", "验收受理号": "",
        "收取时间": "", "备注说明": "乙按旧样号送一份"})
    check("乙按旧样号送检被退回（签条只授权甲）",
          mat_b["ok"] and mat_b["entry"]["status"] == "已退回",
          mat_b["entry"].get("备注说明", "") if mat_b["entry"] else "")

    print("主场景：从底栖调查查哪份实际能用于验收")
    row_a = get("benthos_survey", rows["a"])
    row_b = get("benthos_survey", rows["b"])
    check("甲的原样记录显示可验收鉴定就是甲的受理号",
          row_a.get("_link_可验收", "").startswith(acc_no),
          f"可验收={row_a.get('_link_可验收')}")
    check("乙的同号记录验收被拒（登记单位不在签条授权内）",
          not action("benthos_survey", rows["b"], "验收鉴定")["ok"])
    confirm = action("benthos_survey", rows["a"], "验收鉴定")
    check("甲的鉴定在底栖调查详情页验收通过",
          confirm["ok"] and confirm["entry"].get("确认受理号") == acc_no,
          confirm.get("message", ""))
    check("验收后材料与签条进入已验收",
          get("identification_material", mat_a_id)["status"] == "已验收"
          and get("sample_use_slip", slip_id)["status"] == "已验收")
    again = action("benthos_survey", rows["a"], "验收鉴定")
    check("重复验收幂等合并", again["ok"] and "重复" in again["message"],
          again.get("message", ""))
    acc_ship2 = action("identification_material", mat_ship_id, "受理鉴定")
    check("验收后船方材料仍不能占位（同一原样只确认一份）", not acc_ship2["ok"])
    confirmed = [m for m in call("GET", "/api/identification_material?size=200")["items"]
                 if m.get("航次编号") == voyage and m.get("样本编号") == "be_13"
                 and m.get("status") == "已验收"]
    check("be_13 已确认材料只有甲的一份",
          len(confirmed) == 1 and confirmed[0].get("提交单位") == unit_a,
          f"已验收={[(m['材料编号'], m['提交单位']) for m in confirmed]}")

    # ── 场景A：断线重发与撤回（甲的终止手续在办，改用协作中的乙办理） ──
    print("场景A：断线重发与撤回，同一原样仍只有一份鉴定可确认")
    slip14 = create("sample_use_slip", {
        "签条编号": f"SLIP-T{stamp}-14", "航次编号": voyage, "样本编号": "be_14",
        "持证单位": unit_b, "验收受理号": "", "实际提交方": "", "接手人": "",
        "收取时间": "", "备注说明": "be_14授权"})
    check("终止手续在办期间不为甲签发新签条",
          not create("sample_use_slip", {
              "签条编号": f"SLIP-T{stamp}-14X", "航次编号": voyage, "样本编号": "be_14x",
              "持证单位": unit_a, "验收受理号": "", "实际提交方": "", "接手人": "",
              "收取时间": "", "备注说明": "终止在办"} )["ok"])
    slip14_id = slip14["entry"]["id"]
    payload14 = {
        "材料编号": f"IM-T{stamp}-A2", "航次编号": voyage, "样本编号": "be_14",
        "提交单位": unit_b, "提交入口": "协作送检", "验收受理号": "",
        "收取时间": "", "备注说明": "be_14鉴定"}
    first = create("identification_material", payload14)
    resend = create("identification_material", payload14)
    check("断线重发合并为同一条材料",
          first["entry"]["id"] == resend["entry"]["id"],
          f"首次id={first['entry']['id']} 重发id={resend['entry']['id']}")
    m14 = first["entry"]["id"]
    acc1 = action("identification_material", m14, "受理鉴定")
    acc2 = action("identification_material", m14, "受理鉴定")
    check("重复受理返回原受理号",
          acc1["entry"]["验收受理号"] == acc2["entry"]["验收受理号"],
          acc2.get("message", ""))
    wd = action("identification_material", m14, "撤回材料")
    check("撤回材料释放受理位", wd["ok"] and wd["entry"]["status"] == "已撤回")
    resend2 = create("identification_material", {
        "材料编号": f"IM-T{stamp}-A3", "航次编号": voyage, "样本编号": "be_14",
        "提交单位": unit_b, "提交入口": "协作送检", "验收受理号": "",
        "收取时间": "", "备注说明": "撤回后重送"})
    check("撤回后可重新送检", resend2["ok"] and resend2["entry"]["status"] == "待受理")
    acc3 = action("identification_material", resend2["entry"]["id"], "受理鉴定")
    check("重送后正常受理", acc3["ok"], acc3.get("message", ""))
    row14 = create("benthos_survey", {
        "调查站点": "黄海监测站A1", "底质类型": "泥质粉砂",
        "采样工具": "箱式采样器0.1m²", "物种组成": "多毛类", "生物量": "待测",
        "调查人": "杨底栖", "调查日期": "2026-12-03",
        "航次编号": voyage, "样本编号": "be_14", "登记单位": unit_b,
        "确认受理号": "", "确认提交方": "", "备注说明": "be_14原样"})
    cfm14 = action("benthos_survey", row14["entry"]["id"], "验收鉴定")
    check("撤回重送后验收通过",
          cfm14["ok"] and cfm14["entry"].get("确认受理号") == acc3["entry"]["验收受理号"])
    n14 = [m for m in call("GET", "/api/identification_material?size=200")["items"]
           if m.get("航次编号") == voyage and m.get("样本编号") == "be_14"
           and m.get("status") == "已验收"]
    check("be_14 已确认材料仍只有一份", len(n14) == 1)

    # ── 场景B：撤回/移交签条的审计字段（乙办理） ─────────────
    print("场景B：被撤回或移交的签条可查出实际提交方、接手人和收取时间")
    slip15 = create("sample_use_slip", {
        "签条编号": f"SLIP-T{stamp}-15", "航次编号": voyage, "样本编号": "be_15",
        "持证单位": unit_b, "验收受理号": "", "实际提交方": "", "接手人": "",
        "收取时间": "", "备注说明": "be_15授权"})
    slip15_id = slip15["entry"]["id"]
    m15 = create("identification_material", {
        "材料编号": f"IM-T{stamp}-A4", "航次编号": voyage, "样本编号": "be_15",
        "提交单位": unit_b, "提交入口": "协作送检", "验收受理号": "",
        "收取时间": "", "备注说明": "be_15鉴定"})
    action("identification_material", m15["entry"]["id"], "受理鉴定")
    action("sample_use_slip", slip15_id, "移交船方")
    s15 = get("sample_use_slip", slip15_id)
    check("已移交签条：实际提交方、接手人、收取时间齐全",
          s15.get("实际提交方") == unit_b and s15.get("接手人") == ship
          and bool(s15.get("收取时间")),
          f"提交方={s15.get('实际提交方')} 接手人={s15.get('接手人')} "
          f"收取时间={s15.get('收取时间')}")
    check("已移交签条提交记录可追溯",
          any(e.get("事件") == "移交船方" for e in s15.get("提交记录", [])))

    slip16 = create("sample_use_slip", {
        "签条编号": f"SLIP-T{stamp}-16", "航次编号": voyage, "样本编号": "be_16",
        "持证单位": unit_b, "验收受理号": "", "实际提交方": "", "接手人": "",
        "收取时间": "", "备注说明": "be_16授权"})
    slip16_id = slip16["entry"]["id"]
    m16 = create("identification_material", {
        "材料编号": f"IM-T{stamp}-A5", "航次编号": voyage, "样本编号": "be_16",
        "提交单位": unit_b, "提交入口": "协作送检", "验收受理号": "",
        "收取时间": "", "备注说明": "be_16鉴定"})
    action("identification_material", m16["entry"]["id"], "受理鉴定")
    action("sample_use_slip", slip16_id, "撤回签条")
    s16 = get("sample_use_slip", slip16_id)
    check("已撤回签条：实际提交方与收取时间仍可查",
          s16["status"] == "已撤回" and s16.get("实际提交方") == unit_b
          and bool(s16.get("收取时间")))
    check("撤回签条联动撤回在办材料",
          get("identification_material", m16["entry"]["id"])["status"] == "已撤回")

    # ── 场景C：合作终止办结联动 ──────────────────────────────
    print("场景C：合作终止办结后签条一律终止")
    end_a = action("cooperation_unit", ids["a"], "结束协作")
    check("甲的合作终止办结", end_a["ok"] and end_a["entry"]["status"] == "已结束")
    end_b = action("cooperation_unit", ids["b"], "结束协作")
    check("乙的合作终止办结", end_b["ok"] and end_b["entry"]["status"] == "已结束")
    check("乙持有的有效签条（be_15）随之终止",
          get("sample_use_slip", slip15_id)["status"] == "已终止")
    check("be_15 在办材料被退回",
          get("identification_material", m15["entry"]["id"])["status"] == "已退回")
    late = create("sample_use_slip", {
        "签条编号": f"SLIP-T{stamp}-17", "航次编号": voyage, "样本编号": "be_17",
        "持证单位": unit_b, "验收受理号": "", "实际提交方": "", "接手人": "",
        "收取时间": "", "备注说明": "终止后再申请"})
    check("协作已结束的单位不能再取得签条", not late["ok"], late.get("message", ""))

    print()
    if FAILURES:
        print(f"共 {len(FAILURES)} 项未通过：{FAILURES}")
        return 1
    print("全部检查通过。结论：be_13 上实际能用于验收并写入已确认材料的，"
          f"是甲凭有效签条送检、取得受理号 {acc_no} 的那份鉴定；"
          "船方接管鉴定因冲突不能占位，乙的同号送检登记即退回。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
