from collections import defaultdict
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from app.scheduler.cpsat import (
    SolverAssignment,
    SolverClass,
    SolverInput,
    SolverLockedEntry,
    SolverPeriod,
    SolverRequirement,
    SolverSubject,
    SolverTeacher,
    solve_timetable_cpsat,
)
from app.services.morning_extractor import parse_ocr_file


def main() -> None:
    tkb7_path = ROOT_DIR / "docs" / "samples" / "ocr" / "tkb7_chinh_thuc.txt"
    out_path = ROOT_DIR / "docs" / "samples" / "out" / "morning_grid.xlsx"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    parsed = parse_ocr_file(tkb7_path)
    classes_names = sorted({e.class_name for e in parsed.entries})
    subj_names = sorted({e.subject_raw for e in parsed.entries})
    teach_names = sorted({e.teacher_raw for e in parsed.entries if e.teacher_raw})

    c_map = {n: i + 1 for i, n in enumerate(classes_names)}
    s_map = {n: i + 1 for i, n in enumerate(subj_names)}
    t_map = {n: i + 1 for i, n in enumerate(teach_names)}
    inv_c = {v: k for k, v in c_map.items()}
    inv_s = {v: k for k, v in s_map.items()}
    inv_t = {v: k for k, v in t_map.items()}

    reqs: dict[tuple[int, int], int] = defaultdict(int)
    cst: dict[tuple[int, int, int], int] = defaultdict(int)
    locked: list[SolverLockedEntry] = []
    pairs: set[tuple[int, int]] = set()
    ref_grid: dict[tuple[str, int, int], str] = {}

    for e in parsed.entries:
        cid, sid, tid = c_map[e.class_name], s_map[e.subject_raw], t_map[e.teacher_raw]
        reqs[(cid, sid)] += 1
        cst[(cid, sid, tid)] += 1
        pairs.add((tid, sid))
        ref_grid[(e.class_name, e.weekday, e.period_index)] = f"{e.subject_raw} - {e.teacher_raw}"
        if e.subject_raw in {"GDTC", "GDQP"}:
            locked.append(SolverLockedEntry(e.weekday, e.period_index, cid, sid, tid, None))

    periods = [SolverPeriod(i, 1, 1, i) for i in range(1, 6)]
    out = solve_timetable_cpsat(
        SolverInput(
            teachers=[SolverTeacher(tid, n, 30, 5, True) for n, tid in t_map.items()],
            classes=[SolverClass(cid, n, None, True) for n, cid in c_map.items()],
            subjects=[
                SolverSubject(
                    sid,
                    n,
                    False,
                    True,
                    auto_schedule=(n not in {"GDTC", "GDQP"}),
                    allow_multi_class_same_slot=(n == "TN-HN"),
                )
                for n, sid in s_map.items()
            ],
            periods=periods,
            requirements=[SolverRequirement(c, s, cnt) for (c, s), cnt in reqs.items()],
            assignments=[
                SolverAssignment(c, s, t, None, periods_quota=cnt)
                for (c, s, t), cnt in cst.items()
            ],
            teacher_subject_pairs=pairs,
            locked_entries=locked,
            unavailabilities=[],
            active_weekdays=[2, 3, 4, 5, 6, 7],
            enable_rooms=False,
            max_consecutive_periods=0,
            allow_empty_morning_slots=True,
        )
    )
    if out.status not in {"OPTIMAL", "FEASIBLE"}:
        raise RuntimeError(f"Solver failed: {out.status} {out.conflicts}")

    solved_grid: dict[tuple[str, int, int], str] = {}
    for e in list(locked) + list(out.entries):
        solved_grid[(inv_c[e.class_id], e.weekday, e.period_id)] = (
            f"{inv_s[e.subject_id]} - {inv_t[e.teacher_id]}"
        )

    wb = Workbook()
    ws_grid = wb.active
    ws_grid.title = "tkb_buoi_sang"
    slots = [(wd, p) for wd in range(2, 8) for p in range(1, 6)]
    headers = ["Lớp"] + [f"T{wd}-Tiết {p}" for wd, p in slots]
    ws_grid.append(headers)
    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    for col_idx in range(1, len(headers) + 1):
        cell = ws_grid.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for cls_name in classes_names:
        row = [cls_name]
        for wd, p in slots:
            row.append(solved_grid.get((cls_name, wd, p), "trống"))
        ws_grid.append(row)

    ws_grid.freeze_panes = "B2"
    ws_grid.column_dimensions["A"].width = 10
    for col_idx in range(2, len(headers) + 1):
        col_letter = ws_grid.cell(row=1, column=col_idx).column_letter
        ws_grid.column_dimensions[col_letter].width = 18

    ws_cmp = wb.create_sheet("so_sanh")
    ws_cmp.append(["Lớp", "Số ô khác TKB7 chính thức", "Danh sách ô khác (thứ, tiết, TKB7, kết quả)"])
    for col_idx in range(1, 4):
        cell = ws_cmp.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font

    total_diff = 0
    print(f"Status: {out.status} | Time: {out.solve_time_seconds:.4f}s")
    print("| Lớp | Số ô khác TKB7 chính thức |")
    print("|---|---:|")
    for cls_name in classes_names:
        diffs: list[str] = []
        for wd, p in slots:
            ref_val = ref_grid.get((cls_name, wd, p), "trống")
            sol_val = solved_grid.get((cls_name, wd, p), "trống")
            if ref_val != sol_val:
                diffs.append(f"(T{wd}, Tiết {p}, '{ref_val}', '{sol_val}')")
        total_diff += len(diffs)
        print(f"| {cls_name} | {len(diffs)} |")
        ws_cmp.append([cls_name, len(diffs), "; ".join(diffs)])

    ws_cmp.column_dimensions["A"].width = 10
    ws_cmp.column_dimensions["B"].width = 26
    ws_cmp.column_dimensions["C"].width = 120
    wb.save(out_path)
    print(f"Total diffs: {total_diff}/{len(classes_names) * 30}")
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    main()

