from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass, field

import openpyxl
import pdfplumber

CLASS_NAME_RE = re.compile(r"\b(10|11|12)\s*[A-ZĐ]\s*\d+\b", re.IGNORECASE)
CLASS_HEADER_RE = re.compile(
    r"^((?:10|11|12)\s*[A-ZĐ]\s*\d+)(?:\s*\(([^)]+)\))?$", re.IGNORECASE
)
WEEKDAY_RE = re.compile(r"(?:thứ|thu|t)\s*([2-7]|hai|ba|tư|tu|năm|nam|sáu|sau|bảy|bay)", re.IGNORECASE)
PERIOD_RE = re.compile(r"^(?:tiết|tiet|ca|buổi|buoi)?\s*(\d+)(?:\s*\(.*\))?$", re.IGNORECASE)
GROUP_PAREN_RE = re.compile(r"^(.+?)\(([^)]+)\)(.*)$")
ALL_GRADE_RE = re.compile(r"^tất\s*cả\s*(10|11|12)$|^tat\s*ca\s*(10|11|12)$", re.IGNORECASE)
PREFIX_NO_SPACE_RE = re.compile(r"^(Bù|CĐ|CN|TT|KT(?!PL))([^\s\-].*)$", re.IGNORECASE)
HSG_RE = re.compile(r"^(HSG)\s*(10|11|12)$", re.IGNORECASE)

WEEKDAY_WORD_MAP = {
    "2": 2,
    "hai": 2,
    "3": 3,
    "ba": 3,
    "4": 4,
    "tư": 4,
    "tu": 4,
    "5": 5,
    "năm": 5,
    "nam": 5,
    "6": 6,
    "sáu": 6,
    "sau": 6,
    "7": 7,
    "bảy": 7,
    "bay": 7,
}

VARIANT_PREFIX_MAP = {
    "bù cđ": "bu",
    "bù": "bu",
    "cđ": "chuyen_de",
    "cn": "cn",
    "tt": "tt",
    "kt": "kiem_tra",
}

EVENT_KEYWORDS = (
    "họp cb",
    "hop cb",
    "họp cơ quan",
    "hop co quan",
    "chào cờ",
    "chao co",
    "sinh hoạt dưới cờ",
)


def normalize_text(value: str | None) -> str:
    if not value:
        return ""
    text = unicodedata.normalize("NFC", str(value))
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text.strip()


def normalize_inline(value: str | None) -> str:
    text = normalize_text(value)
    return re.sub(r"\s+", " ", text).strip()


def normalize_class_name(value: str | None) -> str:
    text = normalize_inline(value).upper()
    return re.sub(r"\s+", "", text)


def parse_class_header(value: str | None) -> tuple[str | None, str | None]:
    text = normalize_inline(value)
    if not text:
        return None, None
    m = CLASS_HEADER_RE.match(text)
    if not m:
        return None, None
    cls_name = normalize_class_name(m.group(1))
    homeroom = normalize_inline(m.group(2)) if m.group(2) else None
    return cls_name, homeroom


def parse_weekday(value: str | None, allow_bare_digit: bool = False) -> int | None:
    text = normalize_inline(value).lower()
    if not text:
        return None
    if allow_bare_digit and text in {"2", "3", "4", "5", "6", "7"}:
        return int(text)
    m = WEEKDAY_RE.search(text)
    if not m:
        return None
    token = m.group(1).lower()
    return WEEKDAY_WORD_MAP.get(token)


def parse_period_index(value: str | None) -> int | None:
    text = normalize_inline(value)
    if not text:
        return None
    m = PERIOD_RE.match(text)
    if not m:
        return None
    return int(m.group(1))


def expand_group_class_tokens(
    spec: str,
    current_class: str | None,
    known_classes: list[str],
) -> list[str]:
    """Mở rộng biểu thức nhóm lớp như A1,2,3 hoặc 12A1,B5 hoặc tất cả 12."""
    cleaned = normalize_inline(spec)
    all_m = ALL_GRADE_RE.match(cleaned)
    if all_m:
        grade = all_m.group(1) or all_m.group(2)
        matched = [c for c in known_classes if c.startswith(grade)]
        return matched if matched else [f"ALL_{grade}"]

    last_grade: str | None = None
    last_letter: str | None = None
    if current_class:
        cm = re.match(r"^(10|11|12)([A-ZĐ])(\d+)$", normalize_class_name(current_class))
        if cm:
            last_grade, last_letter = cm.group(1), cm.group(2)

    results: list[str] = []
    for raw_tok in re.split(r"[,;]+", cleaned):
        tok = normalize_class_name(raw_tok)
        if not tok:
            continue
        full_m = re.match(r"^(10|11|12)([A-ZĐ])(\d+)$", tok)
        if full_m:
            last_grade, last_letter = full_m.group(1), full_m.group(2)
            results.append(tok)
            continue
        letter_m = re.match(r"^([A-ZĐ])(\d+)$", tok)
        if letter_m:
            last_letter = letter_m.group(1)
            if last_grade:
                results.append(f"{last_grade}{tok}")
            else:
                suffix_matches = [c for c in known_classes if c.endswith(tok)]
                if len(suffix_matches) == 1:
                    last_grade = suffix_matches[0][:2]
                    results.append(suffix_matches[0])
                else:
                    results.append(tok)
            continue
        if tok.isdigit() and last_letter:
            if last_grade:
                results.append(f"{last_grade}{last_letter}{tok}")
            else:
                suffix = f"{last_letter}{tok}"
                suffix_matches = [c for c in known_classes if c.endswith(suffix)]
                if len(suffix_matches) == 1:
                    results.append(suffix_matches[0])
                else:
                    results.append(suffix)
            continue
        results.append(tok)

    # Deduplicate while preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for item in results:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def split_subject_prefix(subject_raw: str) -> tuple[str, str | None, str | None]:
    """Tách tiền tố Bù/CĐ/CN/TT/KT (kể cả khi dính liền như KTToán, Bù CĐHoá; không tách KTPL)."""
    text = normalize_inline(subject_raw)
    if text.lower().startswith("bù cđ"):
        rest = text[5:].strip()
        return f"Bù CĐ {rest}", rest, "bu"
    m = PREFIX_NO_SPACE_RE.match(text)
    if m:
        prefix = m.group(1)
        rest = m.group(2).strip()
        if prefix.lower() == "bù" and rest.lower().startswith("cđ"):
            inner_rest = rest[2:].strip()
            return f"Bù CĐ {inner_rest}", inner_rest, "bu"
        return f"{prefix} {rest}", rest, VARIANT_PREFIX_MAP.get(prefix.lower())
    for p_key, v_kind in VARIANT_PREFIX_MAP.items():
        if text.lower().startswith(p_key + " "):
            rest = text[len(p_key) + 1 :].strip()
            return text, rest, v_kind
    return text, None, None


@dataclass
class ParsedCellEntry:
    weekday: int
    period_index: int
    class_name: str
    raw_cell: str
    subject_raw: str
    subject_base_raw: str | None = None
    variant_kind: str | None = None
    teacher_raw: str | None = None
    is_group: bool = False
    group_classes: list[str] = field(default_factory=list)
    group_label: str | None = None


@dataclass
class ParsedBlockedSlot:
    weekday: int
    period_index: int
    class_name: str
    raw_cell: str


@dataclass
class ParsedSchoolEvent:
    weekday: int
    period_index: int
    title: str
    scope: str = "school"
    class_name: str | None = None


@dataclass
class GridParseResult:
    classes: list[str] = field(default_factory=list)
    homeroom_teachers: dict[str, str] = field(default_factory=dict)
    entries: list[ParsedCellEntry] = field(default_factory=list)
    blocked_slots: list[ParsedBlockedSlot] = field(default_factory=list)
    events: list[ParsedSchoolEvent] = field(default_factory=list)


def _split_cell_lines(raw_cell: str) -> list[str]:
    text = normalize_text(raw_cell)
    if not text:
        return []
    # Join broken hyphen wraps like "Toán-\nHùng" or "Toán học CĐ -\nQuyênT"
    text = re.sub(r"-\s*\n\s*", "-", text)
    raw_lines = [normalize_inline(line) for line in text.split("\n")]
    lines: list[str] = []
    for line in raw_lines:
        if not line or line == "-":
            continue
        # If previous line has '-' and current line is a wrapped continuation (no '-', not x/event/HSG)
        if (
            lines
            and "-" in lines[-1]
            and "-" not in line
            and line.lower() != "x"
            and not _is_event_text(line)
            and not HSG_RE.match(line)
        ):
            lines[-1] = f"{lines[-1]} {line}".strip()
        else:
            lines.append(line)
    return lines


def _parse_single_line(
    line: str,
    weekday: int,
    period_index: int,
    class_name: str,
    known_classes: list[str],
    raw_cell: str,
) -> ParsedCellEntry | None:
    if not line:
        return None

    # Split on last '-' for Môn-Mã
    if "-" in line:
        left, teacher_part = line.rsplit("-", 1)
        left = left.strip()
        teacher_raw = teacher_part.strip() or None
    else:
        left = line
        teacher_raw = None

    # Check group parenthesis e.g. Sinh(A1,2,3) or Anh(tất cả 12)
    gm = GROUP_PAREN_RE.match(left)
    if gm:
        subj_part = gm.group(1).strip()
        group_spec = gm.group(2).strip()
        expanded = expand_group_class_tokens(group_spec, class_name, known_classes)
        norm_subj, base_subj, v_kind = split_subject_prefix(subj_part)
        return ParsedCellEntry(
            weekday=weekday,
            period_index=period_index,
            class_name=class_name,
            raw_cell=raw_cell,
            subject_raw=norm_subj,
            subject_base_raw=base_subj,
            variant_kind=v_kind,
            teacher_raw=teacher_raw,
            is_group=True,
            group_classes=expanded,
            group_label=f"{norm_subj}({group_spec})",
        )

    # Check HSG11 / HSG12
    hm = HSG_RE.match(left)
    if hm:
        grade = hm.group(2)
        grade_classes = [c for c in known_classes if c.startswith(grade)]
        return ParsedCellEntry(
            weekday=weekday,
            period_index=period_index,
            class_name=class_name,
            raw_cell=raw_cell,
            subject_raw=f"HSG{grade}",
            subject_base_raw="HSG",
            variant_kind=None,
            teacher_raw=teacher_raw,
            is_group=True,
            group_classes=grade_classes if grade_classes else [class_name],
            group_label=f"HSG{grade}",
        )

    norm_subj, base_subj, v_kind = split_subject_prefix(left)
    return ParsedCellEntry(
        weekday=weekday,
        period_index=period_index,
        class_name=class_name,
        raw_cell=raw_cell,
        subject_raw=norm_subj,
        subject_base_raw=base_subj,
        variant_kind=v_kind,
        teacher_raw=teacher_raw,
        is_group=False,
        group_classes=[],
    )


def _is_event_text(text: str) -> bool:
    low = normalize_inline(text).lower()
    return any(kw in low for kw in EVENT_KEYWORDS)


def extract_tables_from_excel(content: bytes) -> list[list[list[str]]]:
    wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
    tables: list[list[list[str]]] = []
    for ws in wb.worksheets:
        max_r = ws.max_row or 0
        max_c = ws.max_column or 0
        if max_r == 0 or max_c == 0:
            continue
        grid = [["" for _ in range(max_c)] for _ in range(max_r)]
        for r in range(1, max_r + 1):
            for c in range(1, max_c + 1):
                val = ws.cell(row=r, column=c).value
                if val is not None:
                    grid[r - 1][c - 1] = normalize_text(str(val))
        for merged_range in ws.merged_cells.ranges:
            top_val = grid[merged_range.min_row - 1][merged_range.min_col - 1]
            if top_val:
                for r in range(merged_range.min_row - 1, merged_range.max_row):
                    for c in range(merged_range.min_col - 1, merged_range.max_col):
                        if not grid[r][c]:
                            grid[r][c] = top_val
        tables.append(grid)
    return tables


def extract_tables_from_pdf(content: bytes) -> list[list[list[str]]]:
    tables: list[list[list[str]]] = []
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        for page in pdf.pages:
            for raw_table in page.extract_tables() or []:
                grid = [
                    [normalize_text(cell) if cell is not None else "" for cell in row]
                    for row in raw_table
                ]
                if grid:
                    tables.append(grid)
    return tables


def parse_grid_tables(
    tables: list[list[list[str]]],
    known_classes: list[str] | None = None,
) -> GridParseResult:
    known_norm = [normalize_class_name(c) for c in (known_classes or [])]
    known_set = set(known_norm)
    result = GridParseResult()
    seen_classes: list[str] = []
    seen_events: set[tuple[int, int, str]] = set()

    for grid in tables:
        # Find header row with >= 2 class names (supporting "10A1 (HPhúc)" format)
        header_idx: int | None = None
        col_to_class: dict[int, str] = {}
        wd_col: int | None = None
        period_col: int | None = None
        for r_idx, row in enumerate(grid):
            candidate_cols: dict[int, str] = {}
            cand_wd_col: int | None = None
            cand_period_col: int | None = None
            for c_idx, cell in enumerate(row):
                low_cell = normalize_inline(cell).lower()
                if low_cell in {"thứ", "thu"}:
                    cand_wd_col = c_idx
                elif low_cell in {"tiết", "tiet", "ca"}:
                    cand_period_col = c_idx
                cls_name, homeroom = parse_class_header(cell)
                if cls_name and (cls_name in known_set or CLASS_NAME_RE.fullmatch(cls_name)):
                    candidate_cols[c_idx] = cls_name
                    if homeroom:
                        result.homeroom_teachers[cls_name] = homeroom
                    continue
                norm_c = normalize_class_name(cell)
                if norm_c and norm_c in known_set:
                    candidate_cols[c_idx] = norm_c
            if len(candidate_cols) >= 2 or (len(candidate_cols) == 1 and len(row) <= 4):
                header_idx = r_idx
                col_to_class = candidate_cols
                wd_col = cand_wd_col
                period_col = cand_period_col
                break

        if header_idx is None or not col_to_class:
            continue

        for cls_name in col_to_class.values():
            if cls_name not in seen_classes:
                seen_classes.append(cls_name)

        all_classes = list(dict.fromkeys(known_norm + seen_classes))
        first_class_col = min(col_to_class.keys())

        current_weekday: int | None = None
        for r_idx in range(header_idx + 1, len(grid)):
            row = grid[r_idx]
            if not row:
                continue

            # Detect weekday & period from columns before first class column
            row_weekday: int | None = None
            row_period: int | None = None
            for c_idx in range(min(first_class_col, len(row))):
                cell_val = row[c_idx]
                if not cell_val:
                    continue
                is_wd_col = (wd_col is not None and c_idx == wd_col) or (
                    wd_col is None and first_class_col >= 2 and c_idx == 0
                )
                is_period_col = (period_col is not None and c_idx == period_col)
                if row_weekday is None and not is_period_col:
                    wd = parse_weekday(cell_val, allow_bare_digit=is_wd_col)
                    if wd is not None:
                        row_weekday = wd
                        continue
                if row_period is None:
                    pi = parse_period_index(cell_val)
                    if pi is not None:
                        row_period = pi

            if row_weekday is not None:
                current_weekday = row_weekday
            if current_weekday is None or row_period is None:
                continue

            for c_idx, cls_name in col_to_class.items():
                if c_idx >= len(row):
                    continue
                raw_cell = row[c_idx]
                lines = _split_cell_lines(raw_cell)
                if not lines:
                    continue

                if len(lines) == 1 and lines[0].lower() == "x":
                    result.blocked_slots.append(
                        ParsedBlockedSlot(
                            weekday=current_weekday,
                            period_index=row_period,
                            class_name=cls_name,
                            raw_cell=raw_cell,
                        )
                    )
                    continue

                if len(lines) == 1 and _is_event_text(lines[0]):
                    ev_key = (current_weekday, row_period, lines[0])
                    if ev_key not in seen_events:
                        seen_events.add(ev_key)
                        result.events.append(
                            ParsedSchoolEvent(
                                weekday=current_weekday,
                                period_index=row_period,
                                title=lines[0],
                                scope="school",
                            )
                        )
                    continue

                for line in lines:
                    if line.lower() == "x":
                        result.blocked_slots.append(
                            ParsedBlockedSlot(
                                weekday=current_weekday,
                                period_index=row_period,
                                class_name=cls_name,
                                raw_cell=raw_cell,
                            )
                        )
                        continue
                    if _is_event_text(line):
                        ev_key = (current_weekday, row_period, line)
                        if ev_key not in seen_events:
                            seen_events.add(ev_key)
                            result.events.append(
                                ParsedSchoolEvent(
                                    weekday=current_weekday,
                                    period_index=row_period,
                                    title=line,
                                    scope="school",
                                )
                            )
                        continue
                    parsed_entry = _parse_single_line(
                        line=line,
                        weekday=current_weekday,
                        period_index=row_period,
                        class_name=cls_name,
                        known_classes=all_classes,
                        raw_cell=raw_cell,
                    )
                    if parsed_entry is not None:
                        result.entries.append(parsed_entry)

    result.classes = seen_classes
    return result


def parse_grid_file(
    filename: str,
    content: bytes,
    known_classes: list[str] | None = None,
) -> GridParseResult:
    low = filename.lower()
    if low.endswith(".pdf"):
        tables = extract_tables_from_pdf(content)
    elif low.endswith((".xlsx", ".xlsm")):
        tables = extract_tables_from_excel(content)
    else:
        raise ValueError("Chỉ hỗ trợ file .xlsx, .xlsm hoặc .pdf")
    return parse_grid_tables(tables, known_classes=known_classes)

