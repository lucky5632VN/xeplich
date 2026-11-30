from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
import re
import unicodedata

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
from app.services.conflict_checker import (
    CandidateEntry,
    ConflictConfig,
    ExistingEntry,
    PeriodInfo,
    check_timetable_conflicts,
)
from app.services.grid_parser import (
    GridParseResult,
    normalize_inline,
    parse_grid_file,
    parse_grid_tables,
)

# Các tên môn có thể xuất hiện trong OCR (sắp xếp dài -> ngắn để match chính xác biến thể)
KNOWN_SUBJECT_PREFIXES = [
    "Công nghệ TT",
    "GDKT-PL CĐ",
    "Toán học CĐ",
    "Văn học CĐ",
    "Vật lí CĐ",
    "Địa lí CĐ",
    "TN-HN-cn",
    "Ngoại ngữ",
    "Công nghệ",
    "Toán học",
    "Văn học",
    "Sinh học",
    "Hoá học",
    "Lịch sử",
    "Tin học",
    "GDKT-PL",
    "Vật lí",
    "Địa lí",
    "Đia lí",
    "GDTC",
    "GDQP",
    "GDĐP",
    "TN-HN",
    "Đia",
]

CELL_START_RE = re.compile(
    r"(?=(?:" + "|".join(re.escape(s) for s in KNOWN_SUBJECT_PREFIXES) + r")\s*-)",
    re.UNICODE,
)


def strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in nfkd if unicodedata.category(ch) != "Mn").replace("đ", "d").replace("Đ", "D")


def ocr_text_to_tables(ocr_text: str) -> list[list[list[str]]]:
    """Chuyển văn bản OCR 4 trang của PDF TKB sáng thành danh sách bảng 2D cho grid_parser."""
    pages = re.split(r"==Start of OCR for page \d+==", ocr_text)
    tables: list[list[list[str]]] = []

    for page_block in pages:
        if "THỨ TIẾT" not in page_block:
            continue
        page_block = page_block.split("==End of OCR")[0]
        lines = [ln.strip() for ln in page_block.splitlines() if ln.strip()]

        # Tìm dòng bắt đầu header "THỨ TIẾT ..."
        start_idx = next(i for i, ln in enumerate(lines) if ln.startswith("THỨ TIẾT"))
        # Thu thập các header lớp (10A1 (HPhúc) ...)
        header_tokens: list[str] = ["THỨ", "TIẾT"]
        first_line_rest = lines[start_idx][len("THỨ TIẾT") :].strip()
        buf = [first_line_rest] if first_line_rest else []
        idx = start_idx + 1
        while idx < len(lines) and lines[idx] != "2":
            buf.append(lines[idx])
            idx += 1

        header_str = " ".join(buf)
        # Tách các cặp "10A1 (HPhúc)"
        cls_matches = re.findall(r"(?:10|11|12)[A-ZĐ]\d+\s*\([^)]+\)", header_str)
        header_tokens.extend(cls_matches)
        num_classes = len(cls_matches)
        if num_classes == 0:
            continue

        grid: list[list[str]] = [header_tokens]
        current_wd: str | None = None
        period_chunks: list[tuple[str, str, str]] = []

        # Gom từng dòng tiết (1..5) dưới mỗi thứ (2..7)
        while idx < len(lines):
            ln = lines[idx]
            if ln in {"2", "3", "4", "5", "6", "7"}:
                # Kiểm tra nếu dòng kế là "1" -> đây là mốc thứ mới
                if idx + 1 < len(lines) and lines[idx + 1].startswith("1 "):
                    current_wd = ln
                    idx += 1
                    continue
            if current_wd is not None and re.match(r"^[1-5]\s+", ln):
                p_num = ln[0]
                row_buf = [ln[2:].strip()]
                idx += 1
                while idx < len(lines):
                    nxt = lines[idx]
                    if nxt in {"2", "3", "4", "5", "6", "7"} and idx + 1 < len(lines) and lines[idx + 1].startswith("1 "):
                        break
                    if re.match(r"^[1-5]\s+", nxt):
                        break
                    row_buf.append(nxt)
                    idx += 1
                period_chunks.append((current_wd, p_num, " ".join(row_buf)))
                continue
            idx += 1

        for wd, p_num, row_text in period_chunks:
            row_text = normalize_inline(row_text)
            parts = [p.strip() for p in CELL_START_RE.split(row_text) if p.strip()]
            if len(parts) != num_classes:
                raise ValueError(
                    f"Số ô parse được ({len(parts)}) != {num_classes} ở Thứ {wd} Tiết {p_num}: {row_text}"
                )
            grid.append([wd, p_num, *parts])

        tables.append(grid)

    return tables


def parse_ocr_file(path: Path) -> GridParseResult:
    text = path.read_text(encoding="utf-8")
    tables = ocr_text_to_tables(text)
    return parse_grid_tables(tables)


@dataclass
class FileCheckSummary:
    name: str
    class_count: int
    cell_count: int
    parse_errors: int
    teacher_conflicts: list[dict]


def check_parsed_result(name: str, res: GridParseResult) -> FileCheckSummary:
    # Kiểm tra trùng GV cùng (thứ, tiết)
    slot_teachers: dict[tuple[int, int, str], list[str]] = defaultdict(list)
    parse_errors = 0
    for e in res.entries:
        if not e.subject_raw or not e.teacher_raw:
            parse_errors += 1
            continue
        slot_teachers[(e.weekday, e.period_index, e.teacher_raw)].append(
            f"{e.class_name} ({e.subject_raw})"
        )

    conflicts = []
    for (wd, pi, teacher), usages in sorted(slot_teachers.items()):
        if len(usages) > 1:
            conflicts.append(
                {
                    "weekday": wd,
                    "period": pi,
                    "teacher": teacher,
                    "classes": usages,
                }
            )
    return FileCheckSummary(
        name=name,
        class_count=len(res.classes),
        cell_count=len(res.entries),
        parse_errors=parse_errors,
        teacher_conflicts=conflicts,
    )


def diff_two_timetables(
    ref_a: GridParseResult,
    ref_b: GridParseResult,
) -> list[dict]:
    map_a = {(e.class_name, e.weekday, e.period_index): (e.subject_raw, e.teacher_raw) for e in ref_a.entries}
    map_b = {(e.class_name, e.weekday, e.period_index): (e.subject_raw, e.teacher_raw) for e in ref_b.entries}
    diffs = []
    for key in sorted(set(map_a.keys()) | set(map_b.keys())):
        va = map_a.get(key)
        vb = map_b.get(key)
        if va != vb:
            diffs.append(
                {
                    "class_name": key[0],
                    "weekday": key[1],
                    "period": key[2],
                    "official": f"{va[0]} - {va[1]}" if va else "",
                    "chot": f"{vb[0]} - {vb[1]}" if vb else "",
                }
            )
    return diffs


def find_teacher_code_suspects(codes: list[str]) -> list[dict]:
    suspects: list[dict] = []
    sorted_codes = sorted(set(codes))
    for i in range(len(sorted_codes)):
        for j in range(i + 1, len(sorted_codes)):
            c1, c2 = sorted_codes[i], sorted_codes[j]
            s1, s2 = strip_accents(c1).lower(), strip_accents(c2).lower()
            reason = None
            if s1 == s2:
                reason = "same_without_accents"
            elif s1.rstrip("lt") == s2.rstrip("lt") and len(s1.rstrip("lt")) >= 3:
                reason = "same_root_diff_L_T_suffix"
            elif (s1.endswith(s2) or s2.endswith(s1)) and min(len(s1), len(s2)) >= 3:
                reason = "shared_suffix_or_prefix_initial"
            if reason:
                suspects.append({"code_1": c1, "code_2": c2, "reason": reason})
    return suspects


def extract_and_solve_morning(
    sources: dict[str, GridParseResult],
    official_key: str,
    out_dir: Path,
    timeout_seconds: int = 30,
    reference_weight: int = 0,
) -> dict:
    """Trích xuất 6 CSV chuẩn, kiểm chứng xung đột, và chạy CP-SAT xếp buổi sáng."""
    out_dir.mkdir(parents=True, exist_ok=True)
    official = sources[official_key]

    # 1. classes.csv
    classes_sorted = sorted(official.classes)
    with (out_dir / "classes.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["class_name", "grade", "homeroom_teacher_code", "ban_hoac_nhom"])
        for cls in classes_sorted:
            grade = cls[:2]
            w.writerow([cls, grade, official.homeroom_teachers.get(cls, ""), ""])

    # 2. subjects.csv
    subj_classes: dict[str, set[str]] = defaultdict(set)
    subj_weeks: dict[str, set[str]] = defaultdict(set)
    for wk_name, res in sources.items():
        for e in res.entries:
            subj_classes[e.subject_raw].add(e.class_name)
            subj_weeks[e.subject_raw].add(wk_name)

    with (out_dir / "subjects.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["subject_name", "class_count", "week_count"])
        for subj in sorted(subj_classes.keys()):
            w.writerow([subj, len(subj_classes[subj]), len(subj_weeks[subj])])

    # 3. teacher_codes.csv & teacher_code_suspects.csv
    teacher_pairs: dict[str, set[tuple[str, str]]] = defaultdict(set)
    teacher_weeks: dict[str, set[str]] = defaultdict(set)
    for wk_name, res in sources.items():
        for e in res.entries:
            if e.teacher_raw:
                teacher_pairs[e.teacher_raw].add((e.class_name, e.subject_raw))
                teacher_weeks[e.teacher_raw].add(wk_name)

    with (out_dir / "teacher_codes.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["teacher_code", "full_name", "class_subject_pairs", "week_count"])
        for tc in sorted(teacher_pairs.keys()):
            pairs_str = "; ".join(f"{c}:{s}" for c, s in sorted(teacher_pairs[tc]))
            w.writerow([tc, "", pairs_str, len(teacher_weeks[tc])])

    suspects = find_teacher_code_suspects(list(teacher_pairs.keys()))
    with (out_dir / "teacher_code_suspects.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["code_1", "code_2", "reason"])
        for sp in suspects:
            w.writerow([sp["code_1"], sp["code_2"], sp["reason"]])

    # 4. assignments_candidate.csv
    cs_teachers_by_week: dict[tuple[str, str], dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for wk_name, res in sources.items():
        for e in res.entries:
            if e.teacher_raw:
                cs_teachers_by_week[(e.class_name, e.subject_raw)][wk_name].add(e.teacher_raw)

    confident_assigns: dict[tuple[str, str], str] = {}
    needs_review_assigns: list[tuple[str, str, list[str]]] = []
    with (out_dir / "assignments_candidate.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["class_name", "subject_name", "teacher_codes", "status"])
        for (cls, subj), wk_map in sorted(cs_teachers_by_week.items()):
            all_t = sorted({t for ts in wk_map.values() for t in ts})
            status = "confident" if len(all_t) == 1 else "needs_review"
            if status == "confident":
                confident_assigns[(cls, subj)] = all_t[0]
            else:
                needs_review_assigns.append((cls, subj, all_t))
            w.writerow([cls, subj, "; ".join(all_t), status])

    # 5. periods_per_week.csv & class total check
    cs_counts_by_week: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for wk_name, res in sources.items():
        for e in res.entries:
            cs_counts_by_week[(e.class_name, e.subject_raw)][wk_name] += 1

    week_keys = list(sources.keys())
    official_class_totals: dict[str, int] = defaultdict(int)
    stable_count = 0
    changed_count = 0
    official_reqs: dict[tuple[str, str], int] = {}

    with (out_dir / "periods_per_week.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["class_name", "subject_name", "official_periods", *week_keys, "status"])
        for (cls, subj), wk_counts in sorted(cs_counts_by_week.items()):
            off_cnt = wk_counts.get(official_key, 0)
            if off_cnt > 0:
                official_class_totals[cls] += off_cnt
                official_reqs[(cls, subj)] = off_cnt
            distinct_vals = {wk_counts.get(k, 0) for k in week_keys}
            is_stable = len(distinct_vals) == 1
            if is_stable:
                stable_count += 1
            else:
                changed_count += 1
            w.writerow(
                [cls, subj, off_cnt, *[wk_counts.get(k, 0) for k in week_keys], "confident" if is_stable else "needs_review"]
            )

    classes_not_30 = [
        (cls, total) for cls, total in sorted(official_class_totals.items()) if total != 30
    ]

    # 6. Chạy CP-SAT buổi sáng trên các cặp confident (hoặc ghi rõ cặp thiếu confident)
    # Lưu ý: nếu có cặp needs_review trong TKB số 7 chính thức, tách riêng báo cáo;
    # đồng thời chạy CP-SAT với tập confident (và thêm bản có fallback theo TKB 7 chính thức nếu cần giải đủ 30 ô)
    official_assign_map = {
        (e.class_name, e.subject_raw): e.teacher_raw
        for e in official.entries
        if e.teacher_raw
    }

    cls_id_map = {cls: idx + 1 for idx, cls in enumerate(classes_sorted)}
    subj_sorted = sorted(subj_classes.keys())
    subj_id_map = {s: idx + 1 for idx, s in enumerate(subj_sorted)}
    teacher_sorted = sorted(teacher_pairs.keys())
    teacher_id_map = {t: idx + 1 for idx, t in enumerate(teacher_sorted)}

    solver_teachers = [
        SolverTeacher(id=teacher_id_map[t], full_name=t, max_periods_per_week=30, max_periods_per_day=5, is_active=True)
        for t in teacher_sorted
    ]
    solver_classes = [
        SolverClass(id=cls_id_map[c], name=c, default_room_id=None, is_active=True)
        for c in classes_sorted
    ]
    solver_subjects = [
        SolverSubject(id=subj_id_map[s], name=s, is_heavy=False, is_active=True)
        for s in subj_sorted
    ]
    solver_periods = [
        SolverPeriod(id=p, session_id=1, session_order=1, index_in_session=p, block_size=1)
        for p in range(1, 6)
    ]

    # Chỉ dùng confident cho lần chạy chính nếu đủ, hoặc báo rõ nếu thiếu confident
    reqs_list = [
        SolverRequirement(class_id=cls_id_map[c], subject_id=subj_id_map[s], periods_per_week=cnt)
        for (c, s), cnt in sorted(official_reqs.items())
    ]

    # Kiểm tra lần chạy chỉ dùng confident
    confident_only_missing = [
        (c, s) for (c, s) in official_reqs if (c, s) not in confident_assigns
    ]

    # Với lần chạy chính trên dữ liệu thật (để lấp đủ 30 ô/lớp), dùng confident_assigns và báo cáo riêng các cặp needs_review
    # Nếu confident_only_missing khác rỗng, ta chạy thử cả 2:
    # (a) strict_confident (loại needs_review -> kiểm tra H1 báo lỗi đúng)
    # (b) full_with_official_fallback (dùng TKB 7 chính thức cho cặp needs_review để xếp đủ 1110 ô)
    assigns_full = [
        SolverAssignment(
            class_id=cls_id_map[c],
            subject_id=subj_id_map[s],
            teacher_id=teacher_id_map[confident_assigns.get((c, s), official_assign_map[(c, s)])],
            room_id=None,
        )
        for (c, s) in sorted(official_reqs.keys())
    ]
    ts_pairs_full = {(a.teacher_id, a.subject_id) for a in assigns_full}

    ref_entries = [
        SolverLockedEntry(
            weekday=e.weekday,
            period_id=e.period_index,
            class_id=cls_id_map[e.class_name],
            subject_id=subj_id_map[e.subject_raw],
            teacher_id=teacher_id_map[e.teacher_raw],
            room_id=None,
        )
        for e in official.entries
        if e.teacher_raw and e.class_name in cls_id_map and e.subject_raw in subj_id_map
    ]

    solver_inp = SolverInput(
        teachers=solver_teachers,
        classes=solver_classes,
        subjects=solver_subjects,
        periods=solver_periods,
        requirements=reqs_list,
        assignments=assigns_full,
        teacher_subject_pairs=ts_pairs_full,
        locked_entries=[],
        unavailabilities=[],
        active_weekdays=[2, 3, 4, 5, 6, 7],
        enable_rooms=False,
        max_consecutive_periods=4,
        timeout_seconds=timeout_seconds,
        morning_session_id=1,
        require_morning_full_grid=True,
        reference_entries=ref_entries if reference_weight > 0 else [],
        reference_weight=reference_weight,
    )
    solver_out = solve_timetable_cpsat(solver_inp)

    # Kiểm chứng qua conflict_checker trước khi ghi
    hard_errors_count = 0
    if solver_out.status in {"OPTIMAL", "FEASIBLE"}:
        t_by_id = {t.id: t for t in solver_teachers}
        c_by_id = {c.id: c for c in solver_classes}
        s_by_id = {s.id: s for s in solver_subjects}
        p_by_id = {p.id: PeriodInfo(id=p.id, session_id=1, index_in_session=p.index_in_session, block_size=1) for p in solver_periods}
        assigned_triples = {(a.class_id, a.subject_id, a.teacher_id) for a in assigns_full}
        cfg = ConflictConfig(
            enable_rooms=False,
            require_unavailability_approval=False,
            max_consecutive_periods=4,
            active_weekdays=[2, 3, 4, 5, 6, 7],
        )
        existing_all = [
            ExistingEntry(
                id=idx + 1,
                weekday=e.weekday,
                period_id=e.period_id,
                class_id=e.class_id,
                subject_id=e.subject_id,
                teacher_id=e.teacher_id,
            )
            for idx, e in enumerate(solver_out.entries)
        ]
        for idx, e in enumerate(solver_out.entries):
            res_chk = check_timetable_conflicts(
                candidate=CandidateEntry(
                    entry_id=idx + 1,
                    school_week_id=1,
                    weekday=e.weekday,
                    period_id=e.period_id,
                    class_id=e.class_id,
                    subject_id=e.subject_id,
                    teacher_id=e.teacher_id,
                ),
                existing_entries=existing_all,
                teachers_by_id=t_by_id,  # type: ignore[arg-type]
                classes_by_id=c_by_id,  # type: ignore[arg-type]
                subjects_by_id=s_by_id,  # type: ignore[arg-type]
                periods_by_id=p_by_id,
                unavailabilities=[],
                assigned_triples=assigned_triples,
                config=cfg,
            )
            if res_chk.has_hard_errors:
                hard_errors_count += len(res_chk.hard_errors)

    # Ghi kết quả ra docs/samples/out/morning_solved.csv và tính diff so với TKB 7 chính thức
    id_to_cls = {v: k for k, v in cls_id_map.items()}
    id_to_subj = {v: k for k, v in subj_id_map.items()}
    id_to_teacher = {v: k for k, v in teacher_id_map.items()}
    official_cell_map = {
        (e.class_name, e.weekday, e.period_index): (e.subject_raw, e.teacher_raw)
        for e in official.entries
    }
    diff_by_class: dict[str, int] = defaultdict(int)
    total_diff = 0

    with (out_dir / "morning_solved.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["class_name", "weekday", "period", "subject_name", "teacher_code"])
        for ge in sorted(solver_out.entries, key=lambda x: (id_to_cls[x.class_id], x.weekday, x.period_id)):
            c_name = id_to_cls[ge.class_id]
            s_name = id_to_subj[ge.subject_id]
            t_code = id_to_teacher[ge.teacher_id]
            w.writerow([c_name, ge.weekday, ge.period_id, s_name, t_code])
            if official_cell_map.get((c_name, ge.weekday, ge.period_id)) != (s_name, t_code):
                diff_by_class[c_name] += 1
                total_diff += 1

    return {
        "class_count": len(classes_sorted),
        "subject_count": len(subj_sorted),
        "teacher_code_count": len(teacher_sorted),
        "suspect_pairs": suspects,
        "confident_assignments": len(confident_assigns),
        "needs_review_assignments": len(needs_review_assigns),
        "confident_only_missing_for_official": len(confident_only_missing),
        "stable_periods_pairs": stable_count,
        "changed_periods_pairs": changed_count,
        "classes_not_30": classes_not_30,
        "solver_status": solver_out.status,
        "solve_time_seconds": solver_out.solve_time_seconds,
        "solved_entries_count": len(solver_out.entries),
        "hard_errors_count": hard_errors_count,
        "diff_total_vs_official": total_diff,
        "diff_by_class": dict(sorted(diff_by_class.items())),
        "subject_class_counts": {s: len(subj_classes[s]) for s in subj_sorted},
    }

