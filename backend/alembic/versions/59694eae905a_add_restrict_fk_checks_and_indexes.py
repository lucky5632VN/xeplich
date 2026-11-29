"""add_restrict_fk_checks_and_indexes

Revision ID: 59694eae905a
Revises: 1aeb4bdb9c65
Create Date: 2026-11-29 22:30:33.700423

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "59694eae905a"
down_revision: Union[str, Sequence[str], None] = "1aeb4bdb9c65"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_FK_NAMING_CONVENTION = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
}


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("teachers", schema=None) as batch_op:
        batch_op.create_check_constraint(
            "ck_teachers_max_week_non_negative",
            "max_periods_per_week >= 0",
        )
        batch_op.create_check_constraint(
            "ck_teachers_max_day_non_negative",
            "max_periods_per_day >= 0",
        )

    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.create_check_constraint(
            "ck_users_role",
            "role IN ('admin', 'teacher')",
        )

    with op.batch_alter_table("teacher_subjects", schema=None) as batch_op:
        batch_op.create_index("ix_teacher_subjects_subject_id", ["subject_id"], unique=False)

    with op.batch_alter_table(
        "class_subject_requirements",
        schema=None,
        naming_convention=_FK_NAMING_CONVENTION,
    ) as batch_op:
        batch_op.drop_constraint("fk_class_subject_requirements_class_id_classes", type_="foreignkey")
        batch_op.drop_constraint(
            "fk_class_subject_requirements_subject_id_subjects", type_="foreignkey"
        )
        batch_op.create_foreign_key(
            "fk_class_subject_requirements_class_id_classes",
            "classes",
            ["class_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_foreign_key(
            "fk_class_subject_requirements_subject_id_subjects",
            "subjects",
            ["subject_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_check_constraint(
            "ck_class_subject_req_periods_non_negative",
            "periods_per_week >= 0",
        )

    with op.batch_alter_table(
        "assignments",
        schema=None,
        naming_convention=_FK_NAMING_CONVENTION,
    ) as batch_op:
        batch_op.create_index("ix_assignments_teacher_id", ["teacher_id"], unique=False)
        batch_op.drop_constraint("fk_assignments_class_id_classes", type_="foreignkey")
        batch_op.drop_constraint("fk_assignments_subject_id_subjects", type_="foreignkey")
        batch_op.drop_constraint("fk_assignments_teacher_id_teachers", type_="foreignkey")
        batch_op.create_foreign_key(
            "fk_assignments_class_id_classes",
            "classes",
            ["class_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_foreign_key(
            "fk_assignments_subject_id_subjects",
            "subjects",
            ["subject_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_foreign_key(
            "fk_assignments_teacher_id_teachers",
            "teachers",
            ["teacher_id"],
            ["id"],
            ondelete="RESTRICT",
        )

    with op.batch_alter_table("teacher_unavailability", schema=None) as batch_op:
        batch_op.create_check_constraint(
            "ck_teacher_unavailability_weekday_range",
            "weekday BETWEEN 2 AND 8",
        )
        batch_op.create_check_constraint(
            "ck_teacher_unavailability_status",
            "status IN ('pending', 'approved', 'rejected')",
        )

    with op.batch_alter_table(
        "timetable_entries",
        schema=None,
        naming_convention=_FK_NAMING_CONVENTION,
    ) as batch_op:
        batch_op.drop_constraint("fk_timetable_entries_class_id_classes", type_="foreignkey")
        batch_op.drop_constraint("fk_timetable_entries_subject_id_subjects", type_="foreignkey")
        batch_op.drop_constraint("fk_timetable_entries_teacher_id_teachers", type_="foreignkey")
        batch_op.create_foreign_key(
            "fk_timetable_entries_class_id_classes",
            "classes",
            ["class_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_foreign_key(
            "fk_timetable_entries_subject_id_subjects",
            "subjects",
            ["subject_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_foreign_key(
            "fk_timetable_entries_teacher_id_teachers",
            "teachers",
            ["teacher_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_check_constraint(
            "ck_timetable_entries_weekday_range",
            "weekday BETWEEN 2 AND 8",
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table(
        "timetable_entries",
        schema=None,
        naming_convention=_FK_NAMING_CONVENTION,
    ) as batch_op:
        batch_op.drop_constraint("ck_timetable_entries_weekday_range", type_="check")
        batch_op.drop_constraint("fk_timetable_entries_class_id_classes", type_="foreignkey")
        batch_op.drop_constraint("fk_timetable_entries_subject_id_subjects", type_="foreignkey")
        batch_op.drop_constraint("fk_timetable_entries_teacher_id_teachers", type_="foreignkey")
        batch_op.create_foreign_key(
            "fk_timetable_entries_class_id_classes",
            "classes",
            ["class_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch_op.create_foreign_key(
            "fk_timetable_entries_subject_id_subjects",
            "subjects",
            ["subject_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch_op.create_foreign_key(
            "fk_timetable_entries_teacher_id_teachers",
            "teachers",
            ["teacher_id"],
            ["id"],
            ondelete="CASCADE",
        )

    with op.batch_alter_table("teacher_unavailability", schema=None) as batch_op:
        batch_op.drop_constraint("ck_teacher_unavailability_status", type_="check")
        batch_op.drop_constraint("ck_teacher_unavailability_weekday_range", type_="check")

    with op.batch_alter_table(
        "assignments",
        schema=None,
        naming_convention=_FK_NAMING_CONVENTION,
    ) as batch_op:
        batch_op.drop_constraint("fk_assignments_class_id_classes", type_="foreignkey")
        batch_op.drop_constraint("fk_assignments_subject_id_subjects", type_="foreignkey")
        batch_op.drop_constraint("fk_assignments_teacher_id_teachers", type_="foreignkey")
        batch_op.create_foreign_key(
            "fk_assignments_class_id_classes",
            "classes",
            ["class_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch_op.create_foreign_key(
            "fk_assignments_subject_id_subjects",
            "subjects",
            ["subject_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch_op.create_foreign_key(
            "fk_assignments_teacher_id_teachers",
            "teachers",
            ["teacher_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch_op.drop_index("ix_assignments_teacher_id")

    with op.batch_alter_table(
        "class_subject_requirements",
        schema=None,
        naming_convention=_FK_NAMING_CONVENTION,
    ) as batch_op:
        batch_op.drop_constraint("ck_class_subject_req_periods_non_negative", type_="check")
        batch_op.drop_constraint("fk_class_subject_requirements_class_id_classes", type_="foreignkey")
        batch_op.drop_constraint(
            "fk_class_subject_requirements_subject_id_subjects", type_="foreignkey"
        )
        batch_op.create_foreign_key(
            "fk_class_subject_requirements_class_id_classes",
            "classes",
            ["class_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch_op.create_foreign_key(
            "fk_class_subject_requirements_subject_id_subjects",
            "subjects",
            ["subject_id"],
            ["id"],
            ondelete="CASCADE",
        )

    with op.batch_alter_table("teacher_subjects", schema=None) as batch_op:
        batch_op.drop_index("ix_teacher_subjects_subject_id")

    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_constraint("ck_users_role", type_="check")

    with op.batch_alter_table("teachers", schema=None) as batch_op:
        batch_op.drop_constraint("ck_teachers_max_day_non_negative", type_="check")
        batch_op.drop_constraint("ck_teachers_max_week_non_negative", type_="check")
