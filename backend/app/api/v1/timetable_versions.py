from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.timetable import TimetableVersion
from app.models.user import User
from app.services.timetable import ensure_week_exists

router = APIRouter(tags=["timetable-versions"])


class TimetableVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_week_id: int
    version_number: int
    status: str
    created_by: int | None
    created_at: datetime
    published_at: datetime | None


@router.get(
    "/school-weeks/{week_id}/versions",
    response_model=list[TimetableVersionOut],
)
def list_week_versions(
    week_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TimetableVersion]:
    ensure_week_exists(db, week_id)
    return list(
        db.scalars(
            select(TimetableVersion)
            .where(TimetableVersion.school_week_id == week_id)
            .order_by(TimetableVersion.version_number.desc())
        ).all()
    )


@router.post(
    "/school-weeks/{week_id}/versions",
    response_model=TimetableVersionOut,
    status_code=status.HTTP_201_CREATED,
)
def create_draft_version(
    week_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> TimetableVersion:
    ensure_week_exists(db, week_id)
    max_num = db.scalar(
        select(func.max(TimetableVersion.version_number)).where(
            TimetableVersion.school_week_id == week_id
        )
    )
    next_num = (max_num or 0) + 1
    version = TimetableVersion(
        school_week_id=week_id,
        version_number=next_num,
        status="draft",
        created_by=current_user.id,
    )
    db.add(version)
    db.commit()
    db.refresh(version)
    return version


@router.post(
    "/timetable-versions/{version_id}/publish",
    response_model=TimetableVersionOut,
)
def publish_version(
    version_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> TimetableVersion:
    version = db.get(TimetableVersion, version_id)
    if not version:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy phiên bản TKB.",
        )

    # Hạ các phiên bản đang published của cùng tuần xuống draft trước khi công bố bản mới
    current_published = db.scalars(
        select(TimetableVersion).where(
            TimetableVersion.school_week_id == version.school_week_id,
            TimetableVersion.status == "published",
            TimetableVersion.id != version.id,
        )
    ).all()
    for pub in current_published:
        pub.status = "draft"
    db.flush()

    version.status = "published"
    version.published_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(version)
    return version

