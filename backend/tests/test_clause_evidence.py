"""条款证据单链路测试。

覆盖需求：
1. 同一合同第七条、第十九条分别命中 R008，两处解除条件不同、证据各自独立；
2. 修正建议「原文摘录」保存实际原句与位置，不再错显合同名称；
3. 采纳按选中的条款证据单确定送审范围，改写第七条不覆盖第十九条；
4. 合同改版后可凭指纹复核已登记建议，历史证据不被新扫描改写；
5. 历史记录只有合同标题、无法还原证据时保留建议并标记待补证，
   且不会自动挪用近期同名合同的摘录；
6. 不允许采用不属于本合同扫描范围的证据单。
"""
from __future__ import annotations

import os
import pytest

os.environ["WORKBENCH_DB"] = "runtime/test_workbench.sqlite3"

pytestmark = pytest.mark.usefixtures("clean_db")

V1_TEXT = """第七条 合同解除：甲方有权根据自身经营需要随时单方解除本合同，且无需承担违约责任。
第八条 保密义务：双方对在合作中知悉的商业秘密承担保密义务。
第十九条 特别解除：乙方有权在甲方迟延付款超过三十日时单方终止本合同，应提前书面通知。"""

V2_TEXT = """第七条 合同解除：甲方有权根据自身经营需要随时单方解除本合同，且无需承担违约责任。
第八条 保密义务：双方对在合作中知悉的商业秘密承担保密义务。
第十九条 特别解除：乙方仅在甲方迟延付款超过六十日且经书面催告后仍未补正的，方可解除本合同。"""

CONTRACT = "单方解约测试合同"


def _scan_and_register(text: str, version: str):
    """扫描并登记全部 R008 风险，返回 (扫描结果, R008风险列表)。"""
    from app.services.clause_scanner import ClauseScannerService
    from app.services.risk_entry import RiskEntryService

    result = ClauseScannerService().scan_contract(CONTRACT, text, text_version=version)
    risks = [
        row for row in RiskEntryService().query_by_contract(CONTRACT)
        if row.get("_rule_id") == "R008"
    ]
    for risk in risks:
        RiskEntryService().run_action(risk["id"], "登记风险")
    return result, risks


def test_r008_hits_two_separate_clauses_with_independent_evidence():
    """第七条与第十九条分别命中 R008，证据单的位置、原句、指纹互不相同。"""
    from app.services.rule_engine import scan_clause

    findings = scan_clause(V1_TEXT, text_version="v1.0")
    r008 = [f for f in findings if f["rule_id"] == "R008"]
    assert len(r008) == 2

    positions = {f["evidence"]["position"] for f in r008}
    assert positions == {"第七条 合同解除", "第十九条 特别解除"}

    seventh, nineteenth = r008
    # 两处解除条件不同，原句必须各自保留
    assert "随时单方解除" in seventh["evidence"]["original_text"]
    assert "迟延付款超过三十日" in nineteenth["evidence"]["original_text"]
    assert seventh["evidence"]["original_text"] != nineteenth["evidence"]["original_text"]
    assert seventh["evidence"]["text_fingerprint"] != nineteenth["evidence"]["text_fingerprint"]
    # 证据ID按条款位置区分，改写其中一条不会覆盖另一条
    assert seventh["evidence"]["evidence_id"] != nineteenth["evidence"]["evidence_id"]
    assert seventh["evidence"]["text_version"] == "v1.0"


def test_risk_and_replacement_keep_real_sentence_instead_of_contract_name():
    """登记风险后，修正建议的原文摘录是条款原句而非合同名称。"""
    from app.services.replacement import ReplacementService
    from app.services.risk_entry import RiskEntryService
    from app.store import store

    result, risks = _scan_and_register(V1_TEXT, "v1.0")
    assert result["findings_count"] >= 2
    assert len(risks) == 2

    # 风险「涉及条款」保存条款位置，不能再是合同名称
    for risk in risks:
        assert risk["涉及条款"] in ("第七条 合同解除", "第十九条 特别解除")
        assert CONTRACT not in risk["涉及条款"]
        assert risk["_evidence"]["original_text"]
        assert risk["_clause_snapshot"]["full_fingerprint"]

    repls = ReplacementService().get_suggestions_for_contract(CONTRACT)
    assert len(repls) == 2
    for repl in repls:
        # 原文摘录必须是被改写条文的实际原句
        assert CONTRACT not in repl["原文摘录"]
        assert repl["条款位置"] in ("第七条 合同解除", "第十九条 特别解除")
        assert repl["原文摘录"].startswith("第")
        assert repl["证据状态"] == "已带证据"
        assert repl["_evidence"]["text_fingerprint"]
        # 扫描报告快照与风险证据引用同一次扫描
        scan = store.find("clause_scanner", repl["_scan_id"])
        assert scan["_clause_snapshot"]["text_version"] == "v1.0"


def test_adopt_nineteenth_does_not_touch_seventh_approval_scope():
    """选第十九条采纳，审批只冻结第十九条位置，第七条不进入送审范围。"""
    from app.services.approval import ApprovalService
    from app.services.replacement import ReplacementService
    from app.store import store

    _scan_and_register(V1_TEXT, "v1.0")
    repl_svc = ReplacementService()
    repls = repl_svc.get_suggestions_for_contract(CONTRACT)
    nineteenth = next(r for r in repls if "第十九条" in r["条款位置"])
    seventh = next(r for r in repls if "第七条" in r["条款位置"])

    # 采纳前可查候选证据单，两张证据单同合同但相互独立
    candidates = repl_svc.evidence_candidates(nineteenth)
    candidate_ids = {c["evidence_id"] for c in candidates}
    assert nineteenth["_evidence"]["evidence_id"] in candidate_ids
    assert seventh["_evidence"]["evidence_id"] in candidate_ids

    chosen_id = nineteenth["_evidence"]["evidence_id"]
    entry, msg = repl_svc.run_action(nineteenth["id"], "采纳建议", evidence_id=chosen_id)
    assert entry is not None, msg
    assert entry["status"] == "已确认"

    approvals = [
        a for a in store.rows("approval")
        if a.get("_replacement_id") == nineteenth["id"]
    ]
    assert len(approvals) == 1
    approval = approvals[0]
    assert approval["条款位置"] == "第十九条 特别解除"
    assert approval["_adopted_positions"] == ["第十九条 特别解除"]
    assert approval["_scan_id"] == nineteenth["_scan_id"]
    assert approval["_text_version"] == "v1.0"
    # 审批携带的原句是第十九条原句，不含第七条内容
    assert "迟延付款超过三十日" in approval["_clause_evidence"]["original_text"]
    assert "随时单方解除" not in approval["_clause_evidence"]["original_text"]
    assert approval["_revision_text"] == nineteenth["修正方案"]

    # 第七条建议仍是草稿，未被顺带采纳或覆盖
    seventh_reloaded = store.find("replacement", seventh["id"])
    assert seventh_reloaded["status"] == "草稿"
    assert "随时单方解除" in seventh_reloaded["原文摘录"]

    # 审批列表可见条款位置，审批人可据此核对
    listed, _ = ApprovalService().list_entries()
    target = next(row for row in listed if row["id"] == approval["id"])
    assert target["条款位置"] == "第十九条 特别解除"
    assert "原文摘录：第十九条" in target["备注说明"]


def test_cannot_adopt_evidence_from_another_contract():
    """证据单不属于本合同扫描范围时拒绝采纳。"""
    from app.services.clause_scanner import ClauseScannerService
    from app.services.replacement import ReplacementService

    _scan_and_register(V1_TEXT, "v1.0")
    # 另一份合同的扫描产生独立证据单
    other = ClauseScannerService().scan_contract(
        "另一份合同", "第七条 合同解除：甲方有权随时单方解除本合同。", text_version="v9.0"
    )
    foreign_evidence_id = other["findings"][0]["evidence"]["evidence_id"]

    repls = ReplacementService().get_suggestions_for_contract(CONTRACT)
    entry, msg = ReplacementService().run_action(
        repls[0]["id"], "采纳建议", evidence_id=foreign_evidence_id
    )
    assert entry is None
    assert "不属于本合同扫描范围" in msg
    # 被拒绝后建议仍是草稿
    assert ReplacementService().get_entry(repls[0]["id"])["status"] == "草稿"


def test_revision_keeps_registered_evidence_and_allows_recheck():
    """合同改版重新扫描后，已登记建议与审批证据保持原文，复核能识别变化。"""
    from app.services.approval import ApprovalService
    from app.services.clause_scanner import ClauseScannerService
    from app.services.replacement import ReplacementService
    from app.store import store

    _scan_and_register(V1_TEXT, "v1.0")
    repl_svc = ReplacementService()
    nineteenth = next(
        r for r in repl_svc.get_suggestions_for_contract(CONTRACT)
        if "第十九条" in r["条款位置"]
    )
    repl_svc.run_action(
        nineteenth["id"], "采纳建议",
        evidence_id=nineteenth["_evidence"]["evidence_id"],
    )
    approval = next(
        a for a in store.rows("approval")
        if a.get("_replacement_id") == nineteenth["id"]
    )

    # 改版前复核：指纹一致
    before = ApprovalService().verify_evidence(approval["id"])
    assert before["verification"] == "consistent"

    # 提交修订版后重新扫描（正文版本 v2.0），第十九条解除条件已改写
    ClauseScannerService().scan_contract(CONTRACT, V2_TEXT, text_version="v2.0")

    after = ApprovalService().verify_evidence(approval["id"])
    assert after["verification"] == "revised"
    assert after["adopted_scan_id"] != after["latest_scan_id"]
    assert after["adopted_text_version"] == "v1.0"
    assert after["latest_text_version"] == "v2.0"
    # 历史送审原句保持 v1 原句，最新原句为 v2 改写后的句子
    assert "迟延付款超过三十日" in after["adopted_text"]
    assert "迟延付款超过六十日" in after["latest_text"]
    assert after["adopted_fingerprint"] != after["latest_fingerprint"]

    # 原建议、原审批上的证据没有被新扫描覆盖
    frozen_approval = store.find("approval", approval["id"])
    assert "迟延付款超过三十日" in frozen_approval["_clause_evidence"]["original_text"]
    frozen_repl = store.find("replacement", nineteenth["id"])
    assert "迟延付款超过三十日" in frozen_repl["原文摘录"]

    # 第七条未改动，单独复核仍为一致
    seventh = next(
        r for r in repl_svc.get_suggestions_for_contract(CONTRACT)
        if "第七条" in r["条款位置"] and r["status"] == "草稿"
    )
    # 先采纳第七条再复核
    repl_svc.run_action(
        seventh["id"], "采纳建议",
        evidence_id=seventh["_evidence"]["evidence_id"],
    )
    seventh_approval = next(
        a for a in store.rows("approval")
        if a.get("_replacement_id") == seventh["id"]
    )
    seventh_check = ApprovalService().verify_evidence(seventh_approval["id"])
    assert seventh_check["verification"] == "consistent"


def test_legacy_record_without_evidence_is_retained_and_marked_need_supplement():
    """历史记录只有合同标题/条款名时保留建议、标记待补证，且禁止采纳送审。"""
    from app.services.approval import ApprovalService
    from app.services.clause_scanner import ClauseScannerService
    from app.services.replacement import ReplacementService
    from app.store import store

    # 种子数据中的历史建议没有证据单
    legacy = next(row for row in store.rows("replacement") if row["id"] == 1)
    assert legacy["证据状态"] == "待补证"
    assert not legacy.get("_evidence")

    # 即便随后扫描了同名合同，也不能自动把新摘录塞进历史建议
    ClauseScannerService().scan_contract(
        legacy["登记编号"], V1_TEXT, text_version="v1.0"
    )
    legacy_reloaded = store.find("replacement", legacy["id"])
    assert legacy_reloaded["证据状态"] == "待补证"
    assert not legacy_reloaded.get("_evidence")

    entry, msg = ReplacementService().run_action(legacy["id"], "采纳建议")
    assert entry is None
    assert "补证" in msg
    # 建议本身仍然保留
    assert store.find("replacement", legacy["id"]) is not None

    # 历史审批同样缺少证据，复核标明 needs_evidence 而不是借用新扫描
    check = ApprovalService().verify_evidence(1)
    assert check["verification"] == "needs_evidence"
    assert check["adopted_fingerprint"] == ""


def test_snapshot_sections_match_risk_referenced_scan():
    """证据单的位置与原文必须能在其引用的那次扫描快照中逐条还原。"""
    from app.services.risk_entry import RiskEntryService
    from app.store import store

    result, risks = _scan_and_register(V1_TEXT, "v1.0")
    scan_id = result["scan_id"]
    scan = store.find("clause_scanner", scan_id)
    snapshot_sections = {s["position"]: s for s in scan["_clause_snapshot"]["sections"]}

    for risk in risks:
        assert risk["_scan_id"] == scan_id
        evidence = risk["_evidence"]
        section = snapshot_sections[evidence["position"]]
        assert section["original_text"] == evidence["original_text"]
        assert section["text_fingerprint"] == evidence["text_fingerprint"]

    # 风险查询按合同关联字段命中，而不是依赖条款位置里包含合同名
    contract_risks = RiskEntryService().query_by_contract(CONTRACT)
    assert {r["id"] for r in contract_risks if r.get("_rule_id") == "R008"} == {
        r["id"] for r in risks
    }
