"""반복 규칙 → 개별 일정 날짜로 펼치기.

홈넷 서버가 반복 일정 업로드를 거부(405)하므로, 반복을 회차별 단일 일정으로 바꿔서 올린다.

규칙(dict):
  unit       'day' | 'week' | 'month'
  every      반복 간격 (2 → 2일/2주/2개월마다)
  weekdays   매주 반복 요일 [0=일 … 6=토]. 비어 있으면 시작일의 요일
  month_mode 'date'(같은 날짜) | 'nth'(같은 순서의 요일, 예: 셋째 화요일)
  count      총 횟수 (첫 일정 포함) — count와 until 중 하나만 사용
  until      종료일 (이 날짜까지)
  period     True면 업로드 기간을 넘지 않음 (엑셀 주기 열로 정한 규칙)
  last       True면 마지막 회차를 종료일(until) 당일로 옮김 (엑셀에 쓴 종료일)
"""
import calendar
import datetime as dt
import math

MAX_OCCURRENCES = 366
WEEKDAYS = "일월화수목금토"
CYCLES = {"매일": ("day", 1), "매주": ("week", 1), "매월": ("month", 1), "분기": ("month", 3), "반기": ("month", 6)}
EXCEL_CYCLES = {**CYCLES, "매분기": ("month", 3), "매반기": ("month", 6), "매년": ("month", 12)}
SITE_FREQ = {"03": ("week", 1), "04": ("month", 1), "05": ("month", 12)}  # 홈넷 rept_freq 코드


def sun_idx(d):
    """date → 0=일 … 6=토"""
    return (d.weekday() + 1) % 7


def _add_months(year, month, n):
    m = month - 1 + n
    return year + m // 12, m % 12 + 1


def _nth_weekday(year, month, wd, nth):
    """해당 월의 nth번째 wd요일(0=일). 없으면 None."""
    first = dt.date(year, month, 1)
    offset = (wd - sun_idx(first)) % 7
    day = 1 + offset + (nth - 1) * 7
    return dt.date(year, month, day) if day <= calendar.monthrange(year, month)[1] else None


def expand(start, rule, default_until):
    """반복 규칙에 따른 시작 날짜 목록. rule이 없으면 [start]."""
    if not rule:
        return [start]
    count = rule.get("count")
    until = rule.get("until") or (None if count else default_until)
    if rule.get("period") and default_until:
        until = min(until, default_until)
    every = max(1, int(rule.get("every") or 1))
    out = []

    def push(d):
        if d < start or (until and d > until):
            return False
        out.append(d)
        return True

    def done():
        return (count and len(out) >= count) or len(out) >= MAX_OCCURRENCES

    unit = rule["unit"]
    if unit == "day":
        d = start
        while not done() and (not until or d <= until):
            push(d)
            d += dt.timedelta(days=every)
    elif unit == "week":
        wds = sorted(set(rule.get("weekdays") or [sun_idx(start)]))
        week0 = start - dt.timedelta(days=sun_idx(start))  # 시작 주의 일요일
        k = 0
        while not done():
            base = week0 + dt.timedelta(weeks=k * every)
            if until and base > until:
                break
            for wd in wds:
                if done():
                    break
                push(base + dt.timedelta(days=wd))
            k += 1
    elif unit == "month":
        nth_mode = rule.get("month_mode") == "nth"
        wd, nth = sun_idx(start), (start.day - 1) // 7 + 1
        k = 0
        while not done():
            y, m = _add_months(start.year, start.month, k * every)
            if until and dt.date(y, m, 1) > until:
                break
            # 그 달에 없는 날짜는 가장 가까운 날로: 31일 → 30일(2월은 28·29일), 다섯째 화요일 → 마지막 화요일
            if nth_mode:
                d = _nth_weekday(y, m, wd, nth) or _nth_weekday(y, m, wd, nth - 1)
            else:
                d = dt.date(y, m, min(start.day, calendar.monthrange(y, m)[1]))
            if d:
                push(d)
            k += 1
            if k > MAX_OCCURRENCES * 2:
                break
    # 엑셀에 쓴 종료일은 마지막 회차를 그날로 옮긴다 (예: 매월 1일 ~ 10/30 → 마지막 회차 10/1 대신 10/30).
    # 업로드 기간을 넘으면 옮기지 않는다
    last = rule.get("until") if rule.get("last") else None
    if last and start <= last and (not until or last <= until):
        if out:
            out[-1] = last
        else:
            out.append(last)
    return out


def cycle_label(rule):
    """목록의 주기 칸에 쓸 이름. 매일·매주·매월·분기·반기·매년, 그 밖에는 'N일·N주·N개월'."""
    if not rule:
        return "-"
    every = int(rule.get("every") or 1)
    if rule["unit"] == "month":
        return {1: "매월", 3: "분기", 6: "반기", 12: "매년"}.get(every, f"{every}개월")
    name, suffix = ("매일", "일") if rule["unit"] == "day" else ("매주", "주")
    return name if every == 1 else f"{every}{suffix}"


def site_cycle(freq, peri):
    """홈넷 반복 일정의 rept_freq(03 매주, 04 매월, 05 매년)와 rept_peri(간격)를 주기 이름으로."""
    unit, base = SITE_FREQ.get(str(freq), ("month", 0))
    if not base:
        return "-"
    return cycle_label({"unit": unit, "every": base * (int(peri) if str(peri).isdigit() and int(peri) else 1)})


def infer_cycle(dates):
    """회차별로 올린 일정의 날짜들에서 주기를 추정한다 (표시용). 규칙이 보이지 않으면 '-'.
    주말·공휴일은 영업일로 옮겨 올리므로 날짜가 며칠 어긋나도 같은 주기로 본다.
    같은 일정을 여러 번 올려 1~3일 차이로 겹친 날짜(영업일 보정 전·후 등)가 있으면 하나로 합쳐 다시 본다."""
    cycle = _infer(dates)
    if cycle == "-":
        merged = []
        for d in sorted(set(dates)):
            if not merged or (d - merged[-1]).days > 3:
                merged.append(d)
        if len(merged) < len(set(dates)):
            cycle = _infer(merged)
    return cycle


def _infer(dates):
    days = sorted(set(dates))
    if len(days) < 2:
        return "-"
    gaps = [(b - a).days for a, b in zip(days, days[1:])]
    if max(gaps) < 7:
        n_weeks = len({d.isocalendar()[:2] for d in days})
        per_day = [sum(d.weekday() == w for d in days) for w in range(7)]
        regular = sum(n >= n_weeks / 3 for n in per_day)  # 자주 나오는 요일 (공휴일로 옮겨진 회차 몇 개는 빼고)
        if max(gaps) == 1 or regular >= 5:
            return "매일"  # 월~금이 늘 있으면 주말·공휴일을 건너뛴 매일 일정 (휴일이 많은 달도 포함)
        week = dt.timedelta(days=7)
        if sum(d + week in days or d + week > days[-1] for d in days) >= 0.8 * len(days):
            return "매주"  # 월·수처럼 한 주에 여러 번 (옮겨진 회차 몇 개는 어긋나도 됨)
        return "-"
    months = [(b.year - a.year) * 12 + b.month - a.month for a, b in zip(days, days[1:])]
    if min(months) >= 1 and max(d.day for d in days) - min(d.day for d in days) <= 6:
        return cycle_label({"unit": "month", "every": math.gcd(*months)})  # 한 달에 한 번, 날짜가 거의 같음
    weeks = [round(g / 7) for g in gaps]
    slack = 3 if len(days) >= 3 else 0  # 두 번뿐이면 우연히 맞을 수 있어 정확한 주 간격만 인정
    if min(weeks) >= 1 and all(abs(g - 7 * w) <= slack for g, w in zip(gaps, weeks)):
        return cycle_label({"unit": "week", "every": math.gcd(*weeks)})
    return "-"


def cycle_span(rule):
    """주기를 대략의 일수로 (주기 칸 정렬용). 반복이 없으면 맨 뒤."""
    if not rule:
        return float("inf")
    return {"day": 1, "week": 7, "month": 30}[rule["unit"]] * int(rule.get("every") or 1)


def label_span(label):
    """주기 이름('매주', '2주', '분기' 등)을 대략의 일수로 (삭제 목록 정렬용). 모르는 값과 '-'는 맨 뒤."""
    names = {"매일": 1, "매주": 7, "매월": 30, "분기": 90, "반기": 180, "매년": 360}
    if label in names:
        return names[label]
    for suffix, days in (("개월", 30), ("일", 1), ("주", 7)):
        if label.endswith(suffix) and label[:-len(suffix)].isdigit():
            return int(label[:-len(suffix)]) * days
    return float("inf")


def describe(rule, start=None):
    """'매주(월,수) · 4회' 같은 짧은 설명."""
    if not rule:
        return "-"
    every = int(rule.get("every") or 1)
    unit = rule["unit"]
    if unit == "day":
        s = "매일" if every == 1 else f"{every}일마다"
    elif unit == "week":
        s = "매주" if every == 1 else f"{every}주마다"
        wds = rule.get("weekdays")
        if wds:
            s += "(" + ",".join(WEEKDAYS[i] for i in sorted(wds)) + ")"
    else:
        s = {1: "매월", 3: "매분기", 6: "매반기", 12: "매년"}.get(every, f"{every}개월마다")
        if start:
            if rule.get("month_mode") == "nth":
                s += f" {'첫둘셋넷다'[(start.day - 1) // 7]}째 {WEEKDAYS[sun_idx(start)]}요일"
            else:
                s += f" {start.day}일"
    if rule.get("count"):
        s += f" · {rule['count']}회"
    elif rule.get("until"):
        s += f" · ~{rule['until']:%m/%d}"
    else:
        s += " · 기간 끝까지"
    return s


def from_excel(rep, unit_val, dow, basis, end_val, count_val, parse_date, cycle=None):
    """양식의 주기·반복 열(반복유무·반복단위·반복요일·반복기준·종료일·반복횟수)을 규칙으로.
    주기가 있으면 반복유무보다 우선하고, '없음'이면 반복하지 않는다. 주기의 잘못된 값은 ValueError.
    주기로 정한 반복은 반복횟수를 무시하고 업로드 기간 끝까지(종료일이 더 빠르면 종료일까지) 등록한다.
    종료일을 쓰면 마지막 회차를 그날로 옮긴다."""
    cycle = "".join(str(cycle or "").split())
    key = cycle or "".join(str(rep or "").split())
    if key not in EXCEL_CYCLES:
        if cycle and cycle != "없음":
            raise ValueError(f"주기 값 오류: {cycle} (매일, 매주, 매월, 분기, 반기, 매년, 없음 중 입력)")
        return None
    try:
        every = int(float(unit_val)) if unit_val not in (None, "") else 1
    except ValueError:
        every = 1
    unit, base = EXCEL_CYCLES[key]
    rule = {"unit": unit, "every": every * base, "count": None, "until": None, "period": bool(cycle)}
    if unit == "week":
        days = [x.strip() for x in str(dow or "").split(",")]
        rule["weekdays"] = [WEEKDAYS.index(x) for x in days if x and x in WEEKDAYS]
    elif unit == "month":
        rule["month_mode"] = "nth" if str(basis or "").strip() == "요일" else "date"
    if end_val not in (None, ""):
        rule["until"] = parse_date(end_val)
        rule["last"] = True
    elif count_val not in (None, "") and not cycle:
        try:
            rule["count"] = int(float(count_val))
        except ValueError:
            pass
    return rule
