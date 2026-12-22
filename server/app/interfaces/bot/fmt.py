import html
import re
from datetime import date


def esc(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=False)


def money(n, lang: str = "vi") -> str:
    s = f"{int(n or 0):,}"
    return (s.replace(",", ".") if lang == "vi" else s) + "đ"


_UNITS = {"k": 1_000, "nghin": 1_000, "nghìn": 1_000, "ngan": 1_000, "ngàn": 1_000,
          "m": 1_000_000, "tr": 1_000_000, "trieu": 1_000_000, "triệu": 1_000_000}
_UNIT_RE = "|".join(sorted(map(re.escape, _UNITS), key=len, reverse=True))


def parse_amount(raw) -> int | None:
    """Integer VND, or None. Accepts (see /money): 450000, 450.000, 450,000đ, 450k, 450 nghìn,
    1tr, 1m, 1M, 1 triệu, 1.5tr, 1,5tr, 1.5M, 1tr5 (= 1.5tr), 1tr250 (= 1.25tr)."""
    if not raw:
        return None
    s = re.sub(r"\s+", "", str(raw).strip().lower())
    s = re.sub(r"(đồng|dong|vnđ|vnd|đ)$", "", s)
    m = re.fullmatch(rf"(\d+(?:[.,]\d+)?)({_UNIT_RE})", s)
    if m:
        n = float(m.group(1).replace(",", "."))
        return int(n * _UNITS[m.group(2)] + 0.5) or None
    m = re.fullmatch(rf"(\d+)({_UNIT_RE})(\d{{1,3}})", s)  # 1tr5, 2tr250, 1m2: the digits after are a fraction
    if m and _UNITS[m.group(2)] == 1_000_000:
        return int(float(f"{m.group(1)}.{m.group(3)}") * 1_000_000 + 0.5) or None
    s = re.sub(r"[.,]", "", s)
    if not re.fullmatch(r"[0-9]+", s):
        return None
    return int(s) or None


def amount_and_title(text) -> tuple[int | None, str | None]:
    """'500000 Pitch rental' -> (500000, 'Pitch rental')."""
    m = re.match(r"^(\S+)\s+(.+)$", (text or "").strip(), re.S)
    if not m:
        return None, None
    return parse_amount(m.group(1)), m.group(2).strip()


def strip_tags(s: str) -> str:
    return re.sub(r"<[^>]+>", "", s)


# 15/10/2026, 15-10-2026, 15/10/26, 15-10-26, or 15/10, 15-10 (this year, or last year's
# if that's within 2 months back and this year's is ahead); one separator throughout
_DATE_RE = re.compile(r"^(.*\S)\s+(\d{1,2})([/-])(\d{1,2})(?:\3(\d{4}|\d{2}))?$", re.S)
# 10/2026, 10-2026: the 1st of that month (a 4-digit year, so it can't be confused with a day and month)
_MONTH_RE = re.compile(r"^(.*\S)\s+(\d{1,2})[/-](\d{4})$", re.S)


def nearest_day(today: date, month: int, day: int, past: bool = False) -> date:
    """A day and month with no year: the year that puts it closest to today (01/01 typed on 22/12 is next
    year's; 28/12 typed in January is last year's). With `past` (money records): this year's, or last year's
    when this year's is still ahead and last year's was in the last 2 months (28/12 typed on 05/01); a date
    further ahead stays ahead so the use case refuses it. ValueError if there's no such day (31/02)."""
    if past:
        d = date(today.year, month, day)
        if d > today:
            try:
                last = date(today.year - 1, month, day)
            except ValueError:
                return d
            if (today - last).days <= 62:
                return last
        return d
    days = []
    for y in (today.year - 1, today.year, today.year + 1):
        try:
            days.append(date(y, month, day))
        except ValueError:
            pass
    if not days:
        raise ValueError("no such day")
    return min(days, key=lambda x: (abs((x - today).days), x < today))


def split_date(text: str, today: date) -> tuple[str, date | None, bool]:
    """'Pitch 15/10' -> ('Pitch', date(this year, 10, 15), True). See /money for the forms.
    The last value is False when the text ends in something date-like that isn't a real day (31/02)."""
    m = _DATE_RE.match((text or "").strip())
    if not m:
        mm = _MONTH_RE.match((text or "").strip())
        if not mm:
            return (text or "").strip(), None, True
        try:
            return mm.group(1).strip(), date(int(mm.group(3)), int(mm.group(2)), 1), True
        except ValueError:
            return mm.group(1).strip(), None, False
    title, d, mo, y = m.group(1).strip(), int(m.group(2)), int(m.group(4)), m.group(5)
    try:
        return title, date(2000 + int(y) if len(y) == 2 else int(y), mo, d) if y else nearest_day(today, mo, d, past=True), True
    except ValueError:
        return title, None, False



_TOKEN = {1: r"(?P<m>\d{1,2})[/-](?P<y>\d{4}|\d{2})",
          3: r"(?P<y>\d{4})\s*[-/ ]?\s*q(?P<n>[1-4])|q(?P<n2>[1-4])\s*[-/ ]?\s*(?P<y2>\d{4})",
          6: r"(?P<y>\d{4})\s*[-/ ]?\s*h(?P<n>[12])|h(?P<n2>[12])\s*[-/ ]?\s*(?P<y2>\d{4})",
          12: r"(?P<y>\d{4})"}
_SEP = r"(?:-|–|đến|den|to)"


def _bounds(m: re.Match, months: int) -> tuple[str, str] | None:
    """A period token -> (first month, last month)."""
    g = m.groupdict()
    y = g.get("y") or g.get("y2")
    y = int(y) + (2000 if len(y) == 2 else 0)
    if months == 1:
        first = int(g["m"])
        if not 1 <= first <= 12:
            return None
    elif months == 12:
        first = 1
    else:
        first = (int(g.get("n") or g.get("n2")) - 1) * months + 1
    if not 2000 <= y <= 2099:
        return None
    start = f"{y:04d}-{first:02d}"
    ey, em = divmod(y * 12 + first - 1 + months - 1, 12)
    return start, f"{ey:04d}-{em + 1:02d}"


def parse_periods(text: str, months: int, default_start: str) -> tuple[str, str | None] | None:
    """Whole periods a plan applies, in the plan's own cycle: "2026Q4 - 2027Q2", "2027Q1" (from, for good),
    "- 2027Q2" (from default_start), "2026H2", "2027", "11/2026 - 03/2027". None when it doesn't read."""
    text = (text or "").strip().lower()
    toks = list(re.finditer(_TOKEN[months], text))
    rest = re.sub(_TOKEN[months], "#", text)
    shape = re.fullmatch(rf"\s*(#)?\s*({_SEP})?\s*(#)?\s*", rest)
    if not toks or len(toks) > 2 or not shape:
        return None
    a, sep, b = shape.groups()
    if len(toks) == 2 and not (a and b):
        return None
    parts = [_bounds(t, months) for t in toks]
    if None in parts:
        return None
    if a and b:
        start, until = parts[0][0], parts[1][1]
    elif a:
        start, until = parts[0][0], None
    elif sep:
        start, until = default_start, parts[0][1]
    else:
        return None
    return (start, until) if until is None or until >= start else None


# ---- matches and contacts, as people note them ---------------------------------------------------------

_MATCH_DATE = re.compile(r"^\s*(?:(?:t[2-7]|cn|chủ nhật|thứ\s*\w+)\s*[,.]?\s*)?(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}|\d{2}))?(?!\d)"
                         r"\s*[:\-–,]?\s*", re.I)
_MATCH_TIME = re.compile(r"(?<![\w])(\d{1,2})(?:h(\d{2})?|:(\d{2}))(?![\w])", re.I)


def parse_match(text: str, today: date) -> dict | None:
    """"7/12 19h FC Moreh @Sân Mỹ Đình (áo trắng)" -> day, at, opponent, place, note. Only the date is needed:
    "30/11" is a date with no opponent yet. None if the line doesn't start with a date."""
    m = _MATCH_DATE.match(text or "")
    if not m:
        return None
    d, mo, y = int(m.group(1)), int(m.group(2)), m.group(3)
    try:
        day = date(int(y) + (2000 if len(y) == 2 else 0), mo, d) if y else nearest_day(today, mo, d)
    except ValueError:
        return None
    rest, place = text[m.end():], None
    if "@" in rest:
        rest, place = rest.split("@", 1)
    notes = re.findall(r"\(([^)]*)\)", rest)
    rest = re.sub(r"\([^)]*\)", " ", rest)
    at = None
    tm = _MATCH_TIME.search(rest)
    if tm and int(tm.group(1)) < 24 and int(tm.group(2) or tm.group(3) or 0) < 60:
        at = f"{int(tm.group(1)):02d}:{int(tm.group(2) or tm.group(3) or 0):02d}"
        rest = rest[:tm.start()] + " " + rest[tm.end():]
    clean = lambda s: " ".join((s or "").strip(" :-–,·.\t").split()) or None  # noqa: E731
    return {"day": day, "at": at, "opponent": clean(rest), "place": clean(place),
            "note": clean(", ".join(n for n in notes if n.strip()))}


_PHONE = re.compile(r"(?<!\d)(\+84|84|0)((?:[ .\-]?\d){9})(?!\d)")


def parse_phone(text: str) -> str | None:
    """A Vietnamese phone number anywhere in the text, as 10 digits: "+84 912 345 678" -> "0912345678"."""
    m = _PHONE.search(text or "")
    return "0" + re.sub(r"\D", "", m.group(2)) if m else None


def show_phone(phone: str | None) -> str:
    """"0912345678" -> "0912 345 678" (Telegram makes it tappable)."""
    return f"{phone[:4]} {phone[4:7]} {phone[7:]}" if phone and len(phone) == 10 else (phone or "")


def parse_contact(text: str) -> dict | None:
    """"FC Moreh (0367 774 669, fb: Dũng Minh)" -> name "FC Moreh", phone "0367774669", note "fb: Dũng Minh".
    The name is what comes before the first bracket, dash or colon; the phone is any Vietnamese number on the
    line; everything else is the note, as written."""
    text = " ".join((text or "").split()).lstrip("-–•* ")
    if not text:
        return None
    phone = parse_phone(text)
    if phone:
        m = _PHONE.search(text)
        text = text[:m.start()] + text[m.end():]
    cut = re.search(r"\s*(\(|\s-\s|\s–\s|:)", text)
    name, rest = (text[:cut.start()], text[cut.start():]) if cut else (text, "")
    rest = re.sub(r"(?i)\b(sđt|sdt|số điện thoại|so dien thoai|phone|tel)\b\s*(là|la)?\s*:?", " ", rest)
    rest = re.sub(r"[()]", " ", rest)
    rest = re.sub(r"\s*,\s*(,\s*)+", ", ", rest)
    note = " ".join(rest.strip(" :-–,").split()) or None
    name = " ".join(name.strip(" :-–,").split())
    return {"name": name, "phone": phone, "note": note} if name else None

