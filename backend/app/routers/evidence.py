"""条款证据单接口：查询建议可选证据、复核审批送审证据与最新扫描是否一致。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.services.approval import ApprovalService
from app.services.replacement import ReplacementService
from app.store import store

router = APIRouter(prefix="/api/evidence", tags=["条款证据"])


@router.get("/replacement/{entry_id}")
def replacement_evidence(entry_id: int) -> dict:
    """返回某条修正建议可选用的条款证据单（同合同扫描归集，去重）。"""
    entry = store.find("replacement", entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"建议条目 {entry_id} 不存在或已归档")
    candidates = ReplacementService().evidence_candidates(entry)
    return {
        "replacement_id": entry_id,
        "replacement_code": entry.get("登记编号", ""),
        "contract_name": entry.get("_contract_name", ""),
        "evidence_state": entry.get("证据状态", "待补证"),
        "own_evidence_id": (entry.get("_evidence") or {}).get("evidence_id", ""),
        "candidates": candidates,
    }


@router.get("/approval/{entry_id}/verification")
def approval_evidence_verification(entry_id: int) -> dict:
    """对照同合同最新扫描快照复核审批节点冻结的条款证据单。"""
    result = ApprovalService().verify_evidence(entry_id)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("message", "审批节点不存在"))
    return result
