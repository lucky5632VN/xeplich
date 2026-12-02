from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.database import get_db
from app.models.user import User
from app.services.firebase_sync import (
    get_firebase_status,
    restore_from_firestore_if_empty,
    sync_backup_to_firestore,
    sync_week_to_firestore,
)

router = APIRouter(prefix="/firebase", tags=["firebase"])


@router.get("/status")
def read_firebase_status(_: User = Depends(require_admin)) -> dict[str, Any]:
    """Kiểm tra trạng thái kết nối Firebase Admin SDK & Cloud Firestore."""
    return get_firebase_status()


@router.post("/sync-backup")
def push_backup_to_firestore(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Đồng bộ toàn bộ dữ liệu nền nhà trường lên Cloud Firestore."""
    try:
        return sync_backup_to_firestore(db)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Không thể đồng bộ lên Firebase: {exc}") from exc


@router.post("/sync-week/{week_id}")
def push_week_to_firestore(
    week_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Đồng bộ thời khoá biểu của một tuần lên Cloud Firestore."""
    try:
        return sync_week_to_firestore(db, week_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Không thể đồng bộ tuần lên Firebase: {exc}") from exc


@router.post("/restore-backup")
def pull_backup_from_firestore(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Khôi phục dữ liệu từ Cloud Firestore nếu cơ sở dữ liệu hiện tại đang trống."""
    try:
        return restore_from_firestore_if_empty(db)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Không thể khôi phục từ Firebase: {exc}") from exc

