from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.assignment_requests import router as assignment_requests_router
from app.api.v1.assignments import router as assignments_router
from app.api.v1.auth import router as auth_router
from app.api.v1.class_subject_requirements import router as requirements_router
from app.api.v1.classes import router as classes_router
from app.api.v1.curriculum_groups import router as curriculum_groups_router
from app.api.v1.excel import router as excel_router
from app.api.v1.firebase_sync import router as firebase_router
from app.api.v1.grid_import import router as grid_import_router
from app.api.v1.lesson_groups import router as lesson_groups_router
from app.api.v1.rooms import router as rooms_router
from app.api.v1.schedule_config import router as schedule_config_router
from app.api.v1.scheduler import router as scheduler_router
from app.api.v1.school_weeks import router as school_weeks_router
from app.api.v1.settings import router as settings_router
from app.api.v1.stats import router as stats_router
from app.api.v1.subjects import router as subjects_router
from app.api.v1.teacher_aliases import router as teacher_aliases_router
from app.api.v1.teacher_subjects import router as teacher_subjects_router
from app.api.v1.teachers import router as teachers_router
from app.api.v1.timetable import router as timetable_router
from app.api.v1.timetable_versions import router as timetable_versions_router
from app.api.v1.unavailability import router as unavailability_router
from app.api.v1.weekly_config import router as weekly_config_router
from app.core.config import settings
from app.core.database import SessionLocal
from app.services.firebase_sync import restore_from_firestore_if_empty

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Khởi động ứng dụng và tự động khôi phục dữ liệu từ Firestore nếu DB đang trống."""
    db = SessionLocal()
    try:
        result = restore_from_firestore_if_empty(db)
        if result.get("restored"):
            logger.info("Đã khôi phục dữ liệu từ Cloud Firestore: %s", result)
    except Exception as exc:
        logger.warning("Bỏ qua khôi phục Firestore khi khởi động: %s", exc)
    finally:
        db.close()
    yield


def create_app() -> FastAPI:
    """Khởi tạo ứng dụng FastAPI."""
    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        debug=settings.debug,
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(auth_router, prefix="/api/v1")
    application.include_router(teachers_router, prefix="/api/v1")
    application.include_router(teacher_aliases_router, prefix="/api/v1")
    application.include_router(subjects_router, prefix="/api/v1")
    application.include_router(teacher_subjects_router, prefix="/api/v1")
    application.include_router(classes_router, prefix="/api/v1")
    application.include_router(curriculum_groups_router, prefix="/api/v1")
    application.include_router(requirements_router, prefix="/api/v1")
    application.include_router(assignments_router, prefix="/api/v1")
    application.include_router(assignment_requests_router, prefix="/api/v1")
    application.include_router(schedule_config_router, prefix="/api/v1")
    application.include_router(school_weeks_router, prefix="/api/v1")
    application.include_router(rooms_router, prefix="/api/v1")
    application.include_router(settings_router, prefix="/api/v1")
    application.include_router(timetable_router, prefix="/api/v1")
    application.include_router(timetable_versions_router, prefix="/api/v1")
    application.include_router(lesson_groups_router, prefix="/api/v1")
    application.include_router(scheduler_router, prefix="/api/v1")
    application.include_router(stats_router, prefix="/api/v1")
    application.include_router(unavailability_router, prefix="/api/v1")
    application.include_router(weekly_config_router, prefix="/api/v1")
    application.include_router(excel_router, prefix="/api/v1")
    application.include_router(grid_import_router, prefix="/api/v1")
    application.include_router(firebase_router, prefix="/api/v1")

    @application.get("/health", tags=["system"])
    def health_check() -> dict[str, str]:
        return {"status": "ok", "app": settings.app_name}

    return application


app = create_app()
