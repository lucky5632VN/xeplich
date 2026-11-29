from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.user import User
from app.schemas.excel import ExcelImportResponse
from app.services.excel_io import (
    VALID_EXCEL_KINDS,
    build_template_workbook,
    export_week_timetable_excel,
    import_excel_data,
)
from app.services.timetable import ensure_week_exists

router = APIRouter(prefix="/excel", tags=["excel"])

_XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _validate_kind(kind: str) -> None:
    if kind not in VALID_EXCEL_KINDS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Loại dữ liệu '{kind}' không hợp lệ. Chỉ hỗ trợ: {', '.join(VALID_EXCEL_KINDS)}.",
        )


@router.get("/template/{kind}")
def download_excel_template(
    kind: str,
    _: User = Depends(get_current_user),
) -> Response:
    _validate_kind(kind)
    content = build_template_workbook(kind)
    return Response(
        content=content,
        media_type=_XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="mau_{kind}.xlsx"'},
    )


@router.post("/import/{kind}", response_model=ExcelImportResponse)
async def import_excel(
    kind: str,
    file: UploadFile = File(...),
    dry_run: bool = Query(default=False),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ExcelImportResponse:
    _validate_kind(kind)
    file_bytes = await file.read()
    try:
        return import_excel_data(db, kind=kind, file_bytes=file_bytes, dry_run=dry_run)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Không thể đọc file Excel: {exc}",
        )


@router.get("/export/school-weeks/{week_id}/timetable")
def export_timetable(
    week_id: int,
    by: str = Query(default="class", pattern="^(class|teacher)$"),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    week = ensure_week_exists(db, week_id)
    content = export_week_timetable_excel(db, week=week, by=by)
    filename = f"tkb_tuan_{week.week_number}_{week.year}_{by}.xlsx"
    return Response(
        content=content,
        media_type=_XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

