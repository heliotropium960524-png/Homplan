"""홈넷 일정 엑셀 양식 읽기 / 기간별 추출."""
import datetime as dt
import os
import re
import shutil
import sys

import openpyxl

import repeat_rule
import workday

HEADERS = ["제목", "장소", "내용", "시작일시", "시작시간", "종료일시", "종료시간", "캘린더",
           "유형", "알림유무", "반복유무", "반복단위", "반복요일", "반복기준", "종료일", "반복횟수"]
ALLDAY_COL = "종일"  # 업로드 파일에만 넣는 표시 열. 홈넷은 모르는 열을 무시하고, automation.py가 이 값을 보고 종일로 바꾼다
ALLDAY_TIMES = (900, 1800)  # 홈넷 엑셀 업로드는 시간이 빈 행을 '잘못된 양식'으로 버리므로 종일 일정에도 시간을 넣는다


def resource_path(*parts):
    """PyInstaller 번들 안/밖 모두에서 리소스 경로를 돌려준다."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


TEMPLATE = resource_path("assets", "sch_sample.xlsx")


def save_template(dest):
    shutil.copyfile(TEMPLATE, dest)


def parse_date(v):
    """20261023 / '2026-10-23' / datetime 등을 date로."""
    if v is None or v == "":
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    m = re.match(r"\s*(\d{4})\D+(\d{1,2})\D+(\d{1,2})", str(v))  # 2026.11.3 / 2026-11-03 / 2026/11/3
    s = "".join(ch for ch in str(v).split(".")[0] if ch.isdigit())
    if not m and len(s) != 8:
        raise ValueError(f"날짜 형식 오류: {v}")
    try:
        return dt.date(*map(int, m.groups())) if m else dt.date(int(s[:4]), int(s[4:6]), int(s[6:]))
    except ValueError:
        raise ValueError(f"없는 날짜: {v}") from None


def parse_time(v):
    """900 / '09:00' / time 등을 'HH:MM'으로."""
    if v is None or v == "":
        return ""
    if isinstance(v, (dt.time, dt.datetime)):
        return v.strftime("%H:%M")
    s = "".join(ch for ch in str(v).split(".")[0] if ch.isdigit()).zfill(4)
    return f"{s[:2]}:{s[2:4]}"


def _fill_merged(ws):
    """세로로 병합한 칸은 첫 행에만 값이 있으므로 아래 행에도 같은 값을 넣는다 (메모리에서만, 원본 파일은 그대로)."""
    for m in list(ws.merged_cells.ranges):
        value = ws.cell(m.min_row, m.min_col).value
        ws.unmerge_cells(str(m))
        for r in range(m.min_row, m.max_row + 1):
            ws.cell(r, m.min_col).value = value


def _normalize_header(header):
    """'시작일'·'종료일'로 쓴 일정 날짜 열을 '시작일시'·'종료일시'로 바꾼 머리글을 돌려준다.
    '종료일'은 반복 종료일 열 이름이기도 하므로, '종료일시' 열이 없을 때 반복 열(반복유무 등)보다 앞에 있는
    '종료일'만 일정 종료일로 본다 (반복 열이 없으면 첫 '종료일'). 반복 열 뒤의 '종료일'은 그대로 반복 종료일."""
    header = ["".join(h.split()) for h in header]  # '시작 일'처럼 머리글 안에 공백이 있어도 같은 열로 본다
    if "시작일시" not in header and "시작일" in header:
        header[header.index("시작일")] = "시작일시"
    if "종료일시" not in header and "종료일" in header:
        rep = [i for i, h in enumerate(header) if h in REPEAT_COLS and h != "종료일"]
        first = header.index("종료일")
        if not rep or first < min(rep):
            header[first] = "종료일시"
    return header


_read_cache = {}  # (경로, 수정 시각, 크기) → (일정, 오류). 목록을 다시 그릴 때마다 엑셀을 새로 읽지 않게


def read_schedules(path, errors=None):
    """첫 시트에서 일정 목록을 읽는다. [{row, 제목, 시작일(date), 시작시간, 종료일, 종료시간, ...}]
    errors에 리스트를 주면 잘못된 행은 건너뛰고 '○행: 이유'를 담는다. 없으면 첫 오류에서 ValueError.
    같은 파일을 다시 읽으면 저장해 둔 결과를 쓴다 (파일을 고쳐 저장하면 수정 시각이 바뀌어 새로 읽음)."""
    st = os.stat(path)
    key = (os.path.abspath(path), st.st_mtime_ns, st.st_size)
    if key not in _read_cache:
        errs = []
        items = _read_schedules(path, errs)
        _read_cache.clear()
        _read_cache[key] = (items, errs)
    items, errs = _read_cache[key]
    if errs and errors is None:
        raise ValueError(errs[0])
    if errors is not None:
        errors.extend(errs)
    return [dict(it) for it in items]  # 호출한 쪽이 반복·옮긴 날짜를 넣어도 저장본은 그대로


def _read_schedules(path, errors):
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.worksheets[0]
    _fill_merged(ws)
    header = _normalize_header(str(c.value).strip() if c.value is not None else "" for c in ws[1])
    missing = [h for h in ("제목", "시작일시") if h not in header]
    if missing:
        raise ValueError("홈넷 업로드 양식이 아닙니다. (필수 열 없음: "
                         + ", ".join("시작일(시작일시)" if h == "시작일시" else h for h in missing) + ")")
    idx = {h: i for i, h in enumerate(header)}
    items = []
    for r, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        title = row[idx["제목"]]
        if title is None or str(title).strip() == "":
            continue
        get = lambda h: row[idx[h]] if h in idx and idx[h] < len(row) else None
        try:
            start = parse_date(get("시작일시"))
            if start is None:
                raise ValueError("시작일이 비어 있습니다")
            end = parse_date(get("종료일시")) or start
            rule = repeat_rule.from_excel(str(get("반복유무") or ""), get("반복단위"), get("반복요일"),
                                          get("반복기준"), get("종료일"), get("반복횟수"), parse_date, get("주기"))
            if rule and end > start and not rule.get("until"):
                # 반복 일정의 종료일(시작일 옆 열)은 반복이 끝나는 날로 본다. 회차마다 종료일까지 걸친 일정으로
                # 올리면 회차가 겹쳐 매일 들어간 것처럼 보이므로 회차는 하루짜리로, 마지막 회차는 종료일로 옮긴다.
                # 반복 종료일 열이 따로 있으면 그 값을 쓰고 이 종료일은 예전처럼 회차가 끝나는 날로 둔다.
                rule.update(until=end, count=None, last=True)
                end = start
        except (ValueError, TypeError) as e:
            errors.append(f"{r}행: {e}")
            continue
        stime, etime = parse_time(get("시작시간")), parse_time(get("종료시간"))
        if not stime or not etime:  # 홈넷은 두 시간이 모두 비어야 종일로 받고, 하나만 있으면 업로드를 거부한다
            stime = etime = ""
        items.append({
            "row": r,
            "제목": str(title).strip(),
            "장소": str(get("장소") or ""),
            "시작일": start,
            "시작시간": stime,
            "종료일": end,
            "종료시간": etime,
            "캘린더": str(get("캘린더") or ""),
            "rule": rule,  # 엑셀 반복 열에서 읽은 반복 규칙 (없으면 None)
            "raw": dict(zip(header, row)),
        })
    return items


def in_range(item, d_from, d_to):
    return item["시작일"] is not None and d_from <= item["시작일"] <= d_to


REPEAT_COLS = ("반복유무", "반복단위", "반복요일", "반복기준", "종료일", "반복횟수")


def workday_runs(start, end):
    """start~end 안의 영업일을 이어지는 구간 [(시작, 끝), ...]으로 나눈다 (금~월 → 금, 월)."""
    runs, d = [], start
    while d <= end:
        if workday.is_workday(d):
            if runs and runs[-1][1] == d - dt.timedelta(days=1):
                runs[-1] = (runs[-1][0], d)
            else:
                runs.append((d, d))
        d += dt.timedelta(days=1)
    return runs


def occurrence_plan(item, default_until, stats=None):
    """[(원래 날짜, 시작일, 종료일, 회차 시작일), ...]. 원래 날짜는 반복 규칙대로 펼쳐 영업일로 맞춘 날짜이고(같은 날이
    겹치면 하나만), 캘린더 미리보기에서 옮긴 회차(item['moves'] = {원래 날짜: 옮긴 날짜})는 회차 시작일이 옮긴 날짜다.
    여러 날 일정은 주말·공휴일을 빼고 이어지는 영업일 구간마다 한 건으로 나눈다(금~일 → 금, 금~월 → 금 · 월).
    기간이 모두 휴일이면 올리지 않는다(토~일 → 없음, 캘린더에서 옮긴 회차는 옮긴 날 하루). 회차 시작일은 나누기 전 기간의 첫날.
    stats(dict)를 주면 stats['shifted']에 주말·공휴일이라 영업일로 옮긴 회차 수를 더하고,
    stats['holiday']에 휴일을 빼고 나눈 회차 [(제목, 시작일, 종료일, [(시작, 끝), ...]), ...]를 더한다."""
    span = (item["종료일"] - item["시작일"]) if item["종료일"] else dt.timedelta(0)
    raw = repeat_rule.expand(item["시작일"], item.get("rule"), default_until)
    firsts = {}  # 영업일로 맞춘 날짜 → 보정 전 날짜 (같은 날로 겹치면 처음 것)
    for d in raw:
        firsts.setdefault(workday.adjust(d), d)
    if stats is not None and not span:  # 여러 날 일정은 옮기지 않고 휴일을 뺀다
        stats["shifted"] = stats.get("shifted", 0) + sum(workday.adjust(d) != d for d in raw)
    moves = item.get("moves") or {}
    skip = item.get("skip") or ()  # 홈넷에 이미 있거나 엑셀 안에서 겹쳐 올리지 않을 날짜 (옮긴 뒤 날짜 기준)
    plan = []
    for orig in sorted(firsts):
        base = moves.get(orig) or (firsts[orig] if span else orig)
        runs = workday_runs(base, base + span) if span else [(base, base)]
        if not runs and orig in moves:  # 캘린더에서 휴일로 옮긴 회차는 고른 날짜 그대로
            runs = [(base, base)]
        if span and stats is not None and runs != [(base, base + span)]:
            stats.setdefault("holiday", []).append((item.get("제목", ""), base, base + span, runs))
        plan += [(orig, s, e, base) for s, e in runs]
    return sorted((p for p in plan if p[1] not in skip), key=lambda x: x[1])


def title_key(title):
    """중복 비교용 제목 (앞뒤 공백과 겹친 공백은 무시)."""
    return " ".join(str(title or "").split())


def occurrences(item, default_until):
    """일정 하나를 반복 규칙에 따라 [(시작일, 종료일), ...]로 펼친다. (여러 날 일정은 영업일 구간마다 한 건)"""
    return [(s, e) for _, s, e, _ in occurrence_plan(item, default_until)]


def export_items(items, dest, default_until):
    """업로드용 파일을 만든다. 반복 일정은 회차별 단일 일정 행으로 펼친다. 만든 행 수를 돌려준다.

    홈넷 업로드는 모든 시트를 읽으므로 입력 시트 하나만 만들고(작성샘플 시트 제외),
    날짜는 yyyymmdd, 시간은 HHMM 숫자로 맞추고, 반복 열은 비운다(홈넷 서버가 반복 업로드를 거부함).
    종료일시가 비어 있으면 시작일과 같은 날로 올린다. 시간이 비어 있는 종일 일정은 ALLDAY_TIMES와 종일 표시 열을 넣는다.
    """
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "입력양식"
    ws.append(HEADERS + [ALLDAY_COL])
    n = 0
    for it in items:
        raw = it["raw"]
        allday = not it["시작시간"]
        for start, end in occurrences(it, default_until):
            row = []
            for h in HEADERS:
                v = raw.get(h)
                if h == "시작일시":
                    v = int(start.strftime("%Y%m%d"))
                elif h == "종료일시":
                    v = int(end.strftime("%Y%m%d"))
                elif h in ("시작시간", "종료시간"):
                    v = ALLDAY_TIMES[h == "종료시간"] if allday else int(it[h].replace(":", ""))
                elif h in REPEAT_COLS or (isinstance(v, str) and v.strip() == ""):
                    v = None
                row.append(v)
            ws.append(row + ["Y" if allday else None])
            n += 1
    wb.save(dest)
    return n
