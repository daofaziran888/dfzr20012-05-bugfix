"""条款扫描领域服务：集成规则引擎，扫描合同时自动关联风险记录和审查规则。

扫描报告保存本次扫描使用的完整正文快照（含每条原文与指纹、正文版本），
风险记录、修正建议、审批均引用该快照中的条款证据单，保证引文与风险所指的
那一次扫描一致；合同改版后也能凭指纹复核已登记建议。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.rule_engine import (
    calculate_overall_risk,
    get_enabled_rules,
    scan_clause,
    split_clause_sections,
    text_fingerprint,
)
from app.store import store


class ClauseScannerService(BaseModuleService):
    MODULE = "clause_scanner"
    ENTITY = "扫描报告"
    OPERATION_TERM = "确认扫描"
    LIST_FIELDS = ["被扫合同", "扫描范围", "扫描结果", "风险等级", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["被扫合同", "扫描范围", "扫描结果"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认扫描": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    @staticmethod
    def _build_snapshot(contract_name: str, clause_text: str, text_version: str) -> dict[str, Any]:
        """构建本次扫描的不可变正文快照：逐条款原文 + 指纹 + 整体指纹。"""
        sections = split_clause_sections(clause_text)
        return {
            "contract_name": contract_name,
            "text_version": text_version,
            "full_text": clause_text,
            "full_fingerprint": text_fingerprint(clause_text),
            "sections": [
                {
                    "position": section["position"],
                    "original_text": section["text"],
                    "text_fingerprint": text_fingerprint(section["text"]),
                }
                for section in sections
            ],
        }

    def _analyze(
        self,
        entry: dict[str, Any],
        contract_name: str,
        clause_text: str,
        text_version: str,
    ) -> dict[str, Any]:
        """对已登记的扫描报告执行规则匹配并固化快照、证据与待写风险。"""
        findings = scan_clause(
            clause_text, text_version=text_version, scan_id=entry["id"]
        )
        risk_summary = calculate_overall_risk(findings)
        snapshot = self._build_snapshot(contract_name, clause_text, text_version)

        # 列表字段保留汇总，逐条款原文与证据进入快照，避免被后续扫描覆盖
        entry["扫描结果"] = f"共发现{len(findings)}项风险"
        entry["风险等级"] = risk_summary["overall_risk"]
        entry["备注说明"] = (
            f"扫描完成：高风险{risk_summary['high_count']}项、"
            f"中风险{risk_summary['medium_count']}项、"
            f"低风险{risk_summary['low_count']}项"
        )
        entry["_findings"] = findings
        entry["_risk_summary"] = risk_summary
        entry["_clause_snapshot"] = snapshot
        entry["_pending_risk_entries"] = {
            "contract_name": contract_name,
            "scan_id": entry["id"],
            "findings": findings,
            "snapshot": snapshot,
        }
        return {"findings": findings, "risk_summary": risk_summary, "snapshot": snapshot}

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super()._create_entry(values)
        if entry is None:
            return None, missing

        # 自动执行扫描：根据「扫描结果」字段中的条款内容执行规则匹配
        clause_text = str(values.get("扫描结果", ""))
        contract_name = str(values.get("被扫合同", ""))
        text_version = str(values.get("生效版本", "") or "")

        if clause_text and clause_text != "—":
            self._analyze(entry, contract_name, clause_text, text_version)

        return entry, []

    def scan_contract(
        self, contract_name: str, clause_text: str, text_version: str = ""
    ) -> dict[str, Any]:
        """对指定合同执行条款扫描，返回扫描结果和风险发现。

        text_version 标记本次扫描所用正文版本（如 v1/v2），随证据单一并固化，
        后续另一次扫描即便使用更新过的正文也不会改写本次证据。
        """
        # 先以占位文本登记报告取得 scan_id，再用该ID生成全局唯一的证据单
        values = {
            "被扫合同": contract_name,
            "扫描范围": "全部条款",
            "扫描结果": "扫描中…",
        }
        if text_version:
            values["生效版本"] = text_version

        entry_result, missing = self.create_entry(values)
        if entry_result is None:
            return {"scan_id": 0, "error": f"扫描报告登记失败：{missing}"}
        scan_id = entry_result["id"]

        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, scan_id)
            analyzed = self._analyze(entry, contract_name, clause_text, text_version)

        findings = analyzed["findings"]
        risk_summary = analyzed["risk_summary"]
        snapshot = analyzed["snapshot"]

        entry_result["findings"] = [{
            "rule_name": f["rule_name"],
            "risk_level": f["risk_level"],
            "category": f["risk_category"],
            "suggestion": f["suggestion"],
            "resolution": f["resolution"],
            "excerpts": f["matched_excerpts"],
            "evidence": f["evidence"],
        } for f in findings]

        # 写入风险记录到 risk_entry 模块（同一份快照，确保引文出处一致）
        if findings:
            self._auto_create_risk_entries(contract_name, scan_id, findings, snapshot)

        return {
            "scan_id": scan_id,
            "contract_name": contract_name,
            "text_version": text_version,
            "risk_summary": risk_summary,
            "findings_count": len(findings),
            "findings": findings,
            "snapshot": snapshot,
            "enabled_rules_count": len(get_enabled_rules()),
        }

    def _auto_create_risk_entries(
        self,
        contract_name: str,
        scan_id: int,
        findings: list[dict[str, Any]],
        snapshot: dict[str, Any],
    ) -> None:
        """自动将扫描发现的每项风险写入 risk_entry 模块。

        同一规则在不同条款命中会分别建一条风险，各自携带独立条款证据单。
        """
        with store.edit("risk_entry"):
            risk_rows = store.rows("risk_entry")
            max_id = max((int(row.get("id", 0)) for row in risk_rows), default=0)

            for finding in findings:
                max_id += 1
                evidence = finding["evidence"]
                risk_record = {
                    "id": max_id,
                    "风险类型": finding["rule_name"],
                    # 涉及条款固定为命中位置（第X条标题），不再写入合同名称
                    "涉及条款": evidence["position"],
                    "严重程度": finding["risk_level"],
                    "处置状态": "待处置",
                    "登记编号": f"RISK-{max_id:04d}",
                    "负责人": "系统自动",
                    "生效版本": f"scan-{scan_id}",
                    "备注说明": f"扫描发现：{finding['suggestion'][:50]}...",
                    "status": "草稿",
                    "pending": True,
                    "abnormal": finding["risk_level"] == "高风险",
                    "_scan_id": scan_id,
                    "_rule_id": finding["rule_id"],
                    "_resolution": finding["resolution"],
                    "_contract_name": contract_name,
                    "_text_version": snapshot.get("text_version", ""),
                    "_evidence": evidence,
                    "_clause_snapshot": snapshot,
                }
                risk_rows.append(risk_record)
