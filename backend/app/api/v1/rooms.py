from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.academic import Assignment, SchoolClass
from app.models.room import Room
from app.models.timetable import TimetableEntry
from app.models.user import User
from app.schemas.schedule_config import RoomCreate, RoomResponse, RoomUpdate

router = APIRouter(prefix="/rooms", tags=["rooms"])


@router.get("", response_model=list[RoomResponse])
def list_rooms(
    is_active: bool | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Room]:
    stmt = select(Room).order_by(Room.name)
    if is_active is not None:
        stmt = stmt.where(Room.is_active == is_active)
    return list(db.execute(stmt).scalars().all())


@router.post("", response_model=RoomResponse, status_code=status.HTTP_201_CREATED)
def create_room(
    payload: RoomCreate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Room:
    dup = db.execute(select(Room).where(Room.name == payload.name)).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Tên phòng '{payload.name}' đã tồn tại.",
        )
    room = Room(**payload.model_dump())
    db.add(room)
    db.commit()
    db.refresh(room)
    return room


@router.patch("/{room_id}", response_model=RoomResponse)
def update_room(
    room_id: int,
    payload: RoomUpdate,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Room:
    room = db.get(Room, room_id)
    if room is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy phòng học.")
    updates = payload.model_dump(exclude_unset=True)
    for key, value in updates.items():
        setattr(room, key, value)
    db.commit()
    db.refresh(room)
    return room


@router.delete("/{room_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_room(
    room_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    room = db.get(Room, room_id)
    if room is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy phòng học.")
    refs: list[str] = []
    if db.execute(select(func.count()).select_from(TimetableEntry).where(TimetableEntry.room_id == room_id)).scalar_one() > 0:
        refs.append("timetable_entries (thời khoá biểu)")
    if db.execute(select(func.count()).select_from(Assignment).where(Assignment.room_id == room_id)).scalar_one() > 0:
        refs.append("assignments (phân công)")
    if db.execute(select(func.count()).select_from(SchoolClass).where(SchoolClass.default_room_id == room_id)).scalar_one() > 0:
        refs.append("classes (phòng mặc định)")
    if refs:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Không thể xoá phòng học vì còn dữ liệu tham chiếu tại: {', '.join(refs)}. Hãy dùng chức năng Ngừng hoạt động.",
        )
    db.delete(room)
    db.commit()

