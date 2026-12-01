"""修正建议领域服务：采纳建议后触发审批流程，审批通过后触发签章。

采纳时必须选定一张条款证据单：送审范围（合同、扫描版本、条款位置、原句、改写）
随证据单冻结到审批节点。同一合同第七条与第十九条分别命中时，两张证据单相互独立，
改写第七条不会顺带覆盖第十九条。历史记录无法还原证据时保留建议并标记待补证，
不会自动挪用近期同名合同的摘录。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class ReplacementService(BaseModuleService):
    MODULE = "replacement"
    ENTITY = "建议条目"
    OPERATION_TERM = "采纳建议"
    LIST_FIELDS = ["原文摘录", "条款位置", "证据状态", "风险说明", "修正方案", "增补条款", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["原文摘录", "风险说明", "修正方案"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"采纳建议": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def run_action(
        self, entry_id: int, action: str, evidence_id: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        """采纳建议后自动创建审批节点。

        evidence_id 为本次采纳选定的条款证据单；缺省时使用建议自带证据，
        自带证据缺失（历史待补证记录）则拒绝采纳并提示补证。
        """
        selected_evidence: dict[str, Any] | None = None
        with store.edit(self.MODULE):
            if action == "采纳建议":
                entry = store.find(self.MODULE, entry_id)
                if entry is None:
                    return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
                selected_evidence, msg = self._select_evidence(entry, evidence_id)
                if selected_evidence is None:
                    return None, msg
                # 先把选定证据固定在建议上，再执行状态流转
                entry["_selected_evidence"] = selected_evidence
                entry["证据状态"] = "已带证据"
                entry["条款位置"] = selected_evidence.get("position", entry.get("条款位置", ""))
            entry, msg = super()._run_action(entry_id, action)
        # 在 edit 上下文外创建跨模块记录
        if entry and action == "采纳建议":
            self._create_approval_node(entry, selected_evidence)
        return entry, msg

    def _select_evidence(
        self, entry: dict[str, Any], evidence_id: str | None
    ) -> tuple[dict[str, Any] | None, str]:
        """确定本次采纳实际采用的条款证据单，并校验其属于本合同可选范围。"""
        candidates = self.evidence_candidates(entry)
        own_evidence = entry.get("_evidence")

        if evidence_id is None:
            if own_evidence:
                return own_evidence, ""
            if entry.get("证据状态") == "待补证" or not candidates:
                return None, "该建议缺少条款证据单，需先补证（补录出处与原句）后才能采纳送审"
            return None, "存在多张条款证据单，请选择本次采纳采用的条款位置后再送审"

        chosen = next(
            (candidate for candidate in candidates if candidate.get("evidence_id") == evidence_id),
            None,
        )
        if chosen is None:
            return None, f"条款证据单 {evidence_id} 不属于本合同扫描范围，不能作为送审依据"
        return chosen, ""

    def evidence_candidates(self, entry: dict[str, Any]) -> list[dict[str, Any]]:
        """返回本建议可选用的全部条款证据单（按同合同、同扫描归集，去重）。"""
        rows = store.rows(self.MODULE)
        contract_name = entry.get("_contract_name")
        scan_id = entry.get("_scan_id")
        candidates: list[dict[str, Any]] = []
        seen: set[str] = set()

        def consider(row: dict[str, Any]) -> None:
            evidence = row.get("_evidence")
            if not evidence:
                return
            key = str(evidence.get("evidence_id", ""))
            if key and key not in seen:
                seen.add(key)
                candidates.append(evidence)

        for row in rows:
            if row.get("id") == entry.get("id"):
                consider(row)
            elif contract_name and row.get("_contract_name") == contract_name:
                # 同合同的其他建议：优先同一次扫描，其他扫描的证据也允许显式选择
                consider(row)
            elif scan_id and row.get("_scan_id") == scan_id:
                consider(row)
        return candidates

    def _create_approval_node(
        self, replacement: dict[str, Any], selected_evidence: dict[str, Any] | None
    ) -> None:
        """为采纳的修正建议创建审批节点，送审范围按选定条款证据单冻结。"""
        evidence = selected_evidence or replacement.get("_selected_evidence") or {}
        with store.edit("approval"):
            approval_rows = store.rows("approval")
            max_id = max((int(row.get("id", 0)) for row in approval_rows), default=0) + 1

            position = str(evidence.get("position", replacement.get("条款位置", "")))
            original_text = str(evidence.get("original_text", replacement.get("原文摘录", "")))
            text_version = str(
                evidence.get("text_version") or replacement.get("_text_version", "")
            )
            scope_lines = [
                f"修正建议「{replacement.get('登记编号', '')}」已采纳，待审批",
                f"送审合同：{replacement.get('_contract_name', '') or '（历史记录待补证）'}",
                f"采用扫描：scan-{replacement.get('_scan_id', '')}｜正文版本：{text_version or '未标注'}",
                f"送审位置清单：{position or '（缺少条款位置，需补证）'}",
                f"改写位置：{position or '（缺少条款位置，需补证）'}",
                f"原文摘录：{original_text or '（缺少原句，需补证）'}",
                f"修正方案：{replacement.get('修正方案', '')}",
            ]

            approval_record = {
                "id": max_id,
                "审批人": replacement.get("负责人", ""),
                "审批意见": "",
                "审批时间": "",
                "流转状态": "待审批",
                "条款位置": position,
                "登记编号": f"APPR-{max_id:04d}",
                "负责人": replacement.get("负责人", ""),
                "生效版本": replacement.get("生效版本", ""),
                "备注说明": "\n".join(scope_lines),
                "status": "草稿",
                "pending": True,
                "abnormal": False,
                "_replacement_id": replacement.get("id"),
                "_replacement_code": replacement.get("登记编号", ""),
                "_contract_name": replacement.get("_contract_name", ""),
                "_scan_id": replacement.get("_scan_id"),
                "_text_version": text_version,
                "_adopted_positions": [position] if position else [],
                "_clause_evidence": evidence,
                "_revision_text": replacement.get("修正方案", ""),
            }
            approval_rows.append(approval_record)

    def get_suggestions_for_contract(self, contract_name: str) -> list[dict[str, Any]]:
        """获取指定合同的所有修正建议（按合同关联字段，不匹配条款原文）。"""
        rows = store.rows(self.MODULE)
        linked = [row for row in rows if row.get("_contract_name") == contract_name]
        if linked:
            return linked
        # 兼容手工登记的历史记录
        return [
            row for row in rows
            if contract_name in str(row.get("原文摘录", ""))
        ]
