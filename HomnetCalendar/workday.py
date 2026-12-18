"""영업일(월~금, 공휴일 제외) 맞추기.

주말·공휴일 일정은 직전 영업일로 옮긴다. 직전 영업일이 전달이면(1일이 휴일인 경우 등)
달을 벗어나지 않도록 다음 영업일로 옮긴다. 공휴일은 holidays 패키지(대체공휴일·선거일 포함)를 쓴다.
"""
import datetime as dt

try:
    import holidays
except ImportError:  # 패키지가 없으면 주말만 휴일로 본다
    holidays = None

_cache = {}


def holiday_names(year):
    """{날짜: 공휴일 이름}"""
    if year not in _cache:
        _cache[year] = dict(holidays.country_holidays("KR", years=year, language="ko")) if holidays else {}
    return _cache[year]


def holiday_name(d):
    return holiday_names(d.year).get(d)


def is_workday(d):
    return d.weekday() < 5 and d not in holiday_names(d.year)


def adjust(d):
    """영업일이면 그대로, 아니면 직전 영업일. 직전 영업일이 전달이면 다음 영업일."""
    if is_workday(d):
        return d
    p = d
    while not is_workday(p):
        p -= dt.timedelta(days=1)
    if p.month == d.month:
        return p
    n = d
    while not is_workday(n):
        n += dt.timedelta(days=1)
    return n
