from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.schedule_config import SystemSetting
from app.models.user import User
from app.schemas.schedule_config import SystemSettingsResponse, SystemSettingsUpdate

router = APIRouter(prefix="/settings", tags=["settings"])

DEFAULT_SETTINGS: dict[str, Any] = {
    "active_weekdays": [2, 3, 4, 5, 6, 7],
    "max_consecutive_periods": 3,
    "enable_rooms": False,
    "require_unavailability_approval": False,
    "solver_timeout_seconds": 30,
}


def get_effective_settings(db: Session) -> dict[str, Any]:
    """Đọc toàn bộ system_settings từ DB và trộn với giá trị mặc định."""
    rows = db.execute(select(SystemSetting)).scalars().all()
    merged = dict(DEFAULT_SETTINGS)
    extra: dict[str, Any] = {}
    for row in rows:
        if row.key in DEFAULT_SETTINGS:
            merged[row.key] = row.value
        else:
            extra[row.key] = row.value
    merged["extra"] = extra
    return merged


@router.get("", response_model=SystemSettingsResponse)
def read_settings(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SystemSettingsResponse:
    return SystemSettingsResponse(**get_effective_settings(db))


@router.patch("", response_model=SystemSettingsResponse)
def update_settings(
    payload: SystemSettingsUpdate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SystemSettingsResponse:
    updates = payload.model_dump(exclude_unset=True)
    if "active_weekdays" in updates and updates["active_weekdays"] is not None:
        days = updates["active_weekdays"]
        if not days or any(d < 2 or d > 8 for d in days) or len(set(days)) != len(days):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Danh sách thứ học (active_weekdays) phải chứa các giá trị duy nhất từ 2 đến 8.",
            )
        updates["active_weekdays"] = sorted(days)

    for key, value in updates.items():
        row = db.execute(select(SystemSetting).where(SystemSetting.key == key)).scalar_one_or_none()
        if row is None:
            db.add(SystemSetting(key=key, value=value))
        else:
            row.value = value
    db.commit()
    return SystemSettingsResponse(**get_effective_settings(db))

