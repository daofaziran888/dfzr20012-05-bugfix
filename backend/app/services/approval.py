"""审批流程领域服务：审批通过后触发签章流程，关联修正建议。

审批节点固定携带采纳时选定的条款证据单（出处、原句、扫描版本、指纹、改写），
审批人据此核对原句与改写位置；合同改版后可调用 verify_evidence 对照最新一次
扫描的正文快照复核已登记建议，而不会改写历史送审证据。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class ApprovalService(BaseModuleService):
    MODULE = "approval"
    ENTITY = "审批节点"
    OPERATION_TERM = "审批通过"
    LIST_FIELDS = ["审批人", "审批意见", "审批时间", "流转状态", "条款位置", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["审批人", "审批意见", "审批时间"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"审批通过": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def run_action(
        self, entry_id: int, action: str, evidence_id: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        """审批通过后自动创建签章记录。

        evidence_id 对审批环节不适用（采纳时证据已冻结到审批节点），保留参数
        以统一资源路由调用签名。
        """
        with store.edit(self.MODULE):
            entry, msg = super()._run_action(entry_id, action)
        # 在 edit 上下文外创建跨模块记录
        if entry and action == "审批通过":
            entry["流转状态"] = str(entry.get("流转状态", "")).replace("待审批", "已审批")
            self._create_stamp_record(entry)
        return entry, msg

    def _create_stamp_record(self, approval: dict[str, Any]) -> None:
        """审批通过后自动创建签章记录到签章管理模块。"""
        with store.edit("stamp"):
            stamp_rows = store.rows("stamp")
            max_id = max((int(row.get("id", 0)) for row in stamp_rows), default=0) + 1
            evidence = approval.get("_clause_evidence") or {}
            position = approval.get("条款位置") or evidence.get("position", "")

            stamp_record = {
                "id": max_id,
                "签章类型": "合同专用章",
                "用章时间": approval.get("审批时间", ""),
                "用章人员": approval.get("审批人", ""),
                "审批单号": approval.get("登记编号", ""),
                "登记编号": f"STAM-{max_id:04d}",
                "负责人": approval.get("审批人", ""),
                "生效版本": approval.get("生效版本", ""),
                "备注说明": "审批通过后自动生成签章申请\n"
                           f"关联审批：{approval.get('登记编号', '')}\n"
                           f"原修正建议：{approval.get('_replacement_code', '')}\n"
                           f"改写位置：{position or '（待补证）'}",
                "status": "草稿",
                "pending": True,
                "abnormal": False,
                "_approval_id": approval.get("id"),
                "_approval_code": approval.get("登记编号", ""),
                "_clause_position": position,
            }
            stamp_rows.append(stamp_record)

    def get_approval_chain(self, replacement_id: int) -> list[dict[str, Any]]:
        """获取某个修正建议的审批流转链。"""
        rows = store.rows(self.MODULE)
        return sorted(
            [row for row in rows if row.get("_replacement_id") == replacement_id],
            key=lambda r: r.get("id", 0),
        )

    def verify_evidence(self, approval_id: int) -> dict[str, Any]:
        """对照同合同最新一次扫描快照复核送审证据。

        - 历史审批缺少证据单：needs_evidence（保留审批，标明补证，不自动借用同名合同摘录）
        - 最新扫描中该位置原文指纹一致：consistent（改版未触及该条）
        - 位置仍在但指纹变化：revised（合同已改版，可追溯新版原句，历史证据保持不变）
        - 最新扫描已找不到该位置：removed
        """
        approval = store.find(self.MODULE, approval_id)
        if approval is None:
            return {"ok": False, "message": f"审批节点 {approval_id} 不存在或已归档"}

        evidence = approval.get("_clause_evidence")
        if not evidence:
            return {
                "ok": True,
                "approval_id": approval_id,
                "verification": "needs_evidence",
                "message": "历史审批未携带条款证据单，仅保留合同标题，需人工补证后复核",
                "position": approval.get("条款位置", ""),
                "adopted_fingerprint": "",
                "latest_fingerprint": "",
                "latest_text": "",
            }

        contract_name = approval.get("_contract_name", "")
        position = evidence.get("position", "")
        adopted_fingerprint = evidence.get("text_fingerprint", "")

        scans = [
            row for row in store.rows("clause_scanner")
            if row.get("被扫合同") == contract_name and row.get("_clause_snapshot")
        ]
        latest_scan = max(scans, key=lambda row: row.get("id", 0), default=None)
        if latest_scan is None:
            return {
                "ok": True,
                "approval_id": approval_id,
                "verification": "needs_evidence",
                "message": "找不到该合同的扫描快照，无法复核，需人工补证",
                "position": position,
                "adopted_fingerprint": adopted_fingerprint,
                "latest_fingerprint": "",
                "latest_text": "",
            }

        snapshot = latest_scan.get("_clause_snapshot", {})
        latest_section = next(
            (sec for sec in snapshot.get("sections", []) if sec.get("position") == position),
            None,
        )
        if latest_section is None:
            verification = "removed"
            message = f"最新扫描（scan-{latest_scan.get('id')}）已无{position}，该条款位置被删除或重新编号"
            latest_fingerprint = ""
            latest_text = ""
        elif latest_section.get("text_fingerprint") == adopted_fingerprint:
            verification = "consistent"
            message = f"{position}原文与采纳时的扫描一致，送审证据仍然有效"
            latest_fingerprint = latest_section.get("text_fingerprint", "")
            latest_text = latest_section.get("original_text", "")
        else:
            verification = "revised"
            message = (
                f"合同已改版：{position}原文相对 scan-{approval.get('_scan_id')} 发生变化，"
                f"历史送审原句保持不变，可对照最新扫描 scan-{latest_scan.get('id')} 复核"
            )
            latest_fingerprint = latest_section.get("text_fingerprint", "")
            latest_text = latest_section.get("original_text", "")

        return {
            "ok": True,
            "approval_id": approval_id,
            "verification": verification,
            "message": message,
            "contract_name": contract_name,
            "position": position,
            "adopted_scan_id": approval.get("_scan_id"),
            "latest_scan_id": latest_scan.get("id"),
            "adopted_text_version": approval.get("_text_version", ""),
            "latest_text_version": snapshot.get("text_version", ""),
            "adopted_fingerprint": adopted_fingerprint,
            "latest_fingerprint": latest_fingerprint,
            "adopted_text": evidence.get("original_text", ""),
            "latest_text": latest_text,
            "revision_text": approval.get("_revision_text", ""),
            "adopted_positions": approval.get("_adopted_positions", []),
        }
