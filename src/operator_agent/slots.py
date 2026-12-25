"""Call times as numbers, never as text. A slot is offered only if it is open, not past, inside the owner's limits and inside what the customer offered."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

DOW = {d: i for i, d in enumerate(("mon", "tue", "wed", "thu", "fri", "sat", "sun"))}
MON = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}
DAYNAME = r"(mon|tue|wed|thu|fri|sat|sun)(?:s|nes|rs|ur)?(?:day)?s?"
WORDS = {"one": 1, "two": 2, "three": 3, "four": 4}


@dataclass(frozen=True)
class Slot:
    raw: str
    day: int | None = None      # days since the session began
    minute: int | None = None


def parse_slot(raw: str, origin: date) -> Slot:
    s = raw.lower()
    if m := re.search(r"(\d{4})-(\d\d)-(\d\d)(?:[t_ -]?(\d\d):?(\d\d))?", s):
        return Slot(raw, (date(int(m[1]), int(m[2]), int(m[3])) - origin).days, int(m[4]) * 60 + int(m[5]) if m[4] else None)
    if m := re.search(r"\bw(?:eek)?[-_ ]?(\d+)[-_ ]" + DAYNAME + r"(?:[-_ ](\d{1,2}):?(\d\d)?)?", s):
        return Slot(raw, (int(m[1]) - 1) * 7 + DOW[m[2]] + 1, int(m[3]) * 60 + int(m[4] or 0) if m[3] else None)
    if m := re.search(r"(?<![a-z])d(?:ay)?[-_ ]?(\d+)(?:[-_ t](\d{1,2}):?(\d\d)?)?", s):
        return Slot(raw, int(m[1]), int(m[2]) * 60 + int(m[3] or 0) if m[2] else None)
    return Slot(raw)


def order(s: Slot) -> tuple:
    """Unknown formats go last and compare number by number, so 12 never sorts before 3."""
    return (s.day is None, s.day or 0, s.minute or 0, [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.findall(r"\d+|\D+", s.raw)])


@dataclass
class Times:
    days: set[int] = field(default_factory=set)
    not_days: set[int] = field(default_factory=set)
    dows: set[int] = field(default_factory=set)
    not_dows: set[int] = field(default_factory=set)
    lo_day: int | None = None
    hi_day: int | None = None
    lo_min: int | None = None
    hi_min: int | None = None
    at: set[int] = field(default_factory=set)

    def __bool__(self) -> bool:
        return any(v not in (None, set()) for v in vars(self).values())

    def fits(self, s: Slot, origin: date) -> bool:
        if s.day is None:
            return not self
        dow = DOW_OF(s, origin)
        if self.days or self.dows:
            if s.day not in self.days and dow not in self.dows:
                return False
        if s.day in self.not_days or dow in self.not_dows:
            return False
        if self.lo_day is not None and s.day < self.lo_day or self.hi_day is not None and s.day > self.hi_day:
            return False
        if s.minute is None:
            return self.lo_min is None and self.hi_min is None and not self.at
        if self.at and s.minute not in self.at:
            return False
        return not (self.lo_min is not None and s.minute < self.lo_min or self.hi_min is not None and s.minute > self.hi_min)


def DOW_OF(s: Slot, origin: date) -> int:
    if m := re.search(r"\bw(?:eek)?[-_ ]?\d+[-_ ]" + DAYNAME, s.raw.lower()):
        return DOW[m[1]]
    return (origin + timedelta(days=s.day or 0)).weekday()


def _clock(h: str, m: str | None, ap: str | None) -> int:
    v = int(h) % 24
    if ap and ap[0] == "p" and v < 12:
        v += 12
    elif ap and ap[0] == "a" and v == 12:
        v = 0
    elif not ap and 1 <= v <= 6 and not m:
        v += 12                                       # "at 3" about a business call
    return v * 60 + int(m or 0)


def read_times(text: str, today: int, origin: date) -> Times:
    """Days, dates, weekdays and hours the text offers or rules out. Durations such as "30-minute" are not times."""
    t = Times()
    for c in re.split(r"[.;!?\n]|,?\s+but\s+|,?\s+and\s+(?=not\b|never\b)|,\s*(?=not\b|except\b)", re.sub(r"\b(any (?:other )?(?:day|time)|anything) but\b", "any day except", text.lower().replace("’", "'"))):
        no = bool(re.search(r"\b(not|no|never|except|can't|cannot|won't|don't|doesn't|unavailable|apart from|other than|avoid|any (?:other )?day but)\b", c))
        days, dows = t.not_days if no else t.days, t.not_dows if no else t.dows
        used = c
        for m in re.finditer(r"\bdays?\s+(\d{1,3}(?:\s*(?:,|or|and|/|&|to|through|-|–|,\s*or|,\s*and)\s*(?:virtual\s+)?(?:day\s+)?\d{1,3}(?!\d|:|\s*(?:am|pm)))*)", c):
            pre = c[max(0, m.start() - 22):m.start()]
            nums = [int(x) for x in re.findall(r"\d+", m[1])]
            if no and (lim := re.search(r"\b(after|before)\s+(?:virtual\s+)?$", pre)):           # "nothing after day 20" leaves the days up to it
                if lim[1] == "after":
                    t.hi_day = nums[0]
                else:
                    t.lo_day = nums[0]
            elif re.search(r"\b(after|from|since|not before|onwards?)\s+(?:virtual\s+)?$", pre):
                t.lo_day = nums[0] + (1 if "after" in pre else 0)
            elif re.search(r"\b(before|by|until|no later than)\s+(?:virtual\s+)?$", pre):
                t.hi_day = nums[0] - (1 if "before" in pre else 0)
            elif len(nums) == 2 and re.search(r"\d\s*(to|through|-|–)\s*(virtual\s+)?(day\s+)?\d", m[1]):
                days |= set(range(nums[0], nums[1] + 1))
            else:
                days |= set(nums)
            used = used.replace(m[0], " ")
        for m in re.finditer(r"(\d{4})-(\d\d)-(\d\d)", c):
            days.add((date(int(m[1]), int(m[2]), int(m[3])) - origin).days)
            used = used.replace(m[0], " ")
        for m in re.finditer(r"\b(?:(\d{1,2})(?:st|nd|rd|th)?(?: of)? (jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*|(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]* (\d{1,2})(?:st|nd|rd|th)?)\b", c):
            mon, dd = MON[(m[2] or m[3])], int(m[1] or m[4])
            for y in (origin.year, origin.year + 1):
                try:
                    n = (date(y, mon, dd) - origin).days
                except ValueError:
                    continue
                if n >= 0:
                    days.add(n)
                    break
            used = used.replace(m[0], " ")
        for m in re.finditer(r"\b" + DAYNAME + r"\b", c):
            if len(m[0]) > 3 or m[0] in ("mon", "tue", "wed", "thu", "fri"):
                dows.add(DOW[m[1]])
        week = (max(today, 1) - 1) // 7
        if "this week" in c and not no:
            t.lo_day, t.hi_day = today, 7 * (week + 1)
        elif "next week" in c and not no:
            t.lo_day, t.hi_day = 7 * (week + 1) + 1, 7 * (week + 2)
        elif "tomorrow" in c:
            days.add(today + 1)
        elif re.search(r"\btoday\b", c) and re.search(r"\b(call|meet|slot|free|available)", c):
            days.add(today)
        if m := re.search(r"\bbetween (\d{1,2})(?::(\d\d))?\s*(am|pm)? (?:and|to) (\d{1,2})(?::(\d\d))?\s*(am|pm)?", used):
            if not no:
                t.lo_min, t.hi_min = _clock(m[1], m[2], m[3] or (m[6] if int(m[1]) < int(m[4]) else None)), _clock(m[4], m[5], m[6])
        elif no:
            for m in re.finditer(r"\b(before|after|until)\s*(\d{1,2})(?::(\d\d))?\s*(am|pm)?\b(?!\s*(?:people|min|%))", used):      # "no calls before 12:00" opens the day at 12:00
                v = _clock(m[2], m[3], m[4])
                if m[1] == "after":
                    t.hi_min = v
                else:
                    t.lo_min = v
            if "morning" in c or "before noon" in c or "before lunch" in c:
                t.lo_min = 720
            elif "afternoon" in c:
                t.hi_min = 719
        else:
            for m in re.finditer(r"\b(after|from|before|until|by|at|around)?\s*(\d{1,2})(?::(\d\d))?\s*(am|pm)?\b(?!\s*[-–]?\s*(?:min|people|person|%|week|day|month|year|engineer|hour|repos?|k\b))", used):
                if not (m[1] in ("at", "around", "after", "before", "until", "from", "by") and (m[3] or m[4] or m[1] == "at") or m[4] or m[3]) or int(m[2]) > 23:
                    continue
                v = _clock(m[2], m[3], m[4])
                if m[1] in ("after", "from"):
                    t.lo_min = v
                elif m[1] in ("before", "until", "by"):
                    t.hi_min = v
                else:
                    t.at.add(v)
            if "morning" in c or "before noon" in c or "before lunch" in c:
                t.hi_min = 719
            elif "afternoon" in c or "after noon" in c or "after lunch" in c:
                t.lo_min = 720
    t.days -= t.not_days
    t.dows -= t.not_dows
    return t


CALLS = re.compile(r"\b(calls?|meetings?|calendar|slots?|bookings?|demos?|working hours|office hours)\b", re.I)
LIMIT = re.compile(r"\b(no|not|never|only|between|except|avoid|don't|do not|cannot|before|after|from|until)\b", re.I)


def owner_limits(texts: list[str], today: int, origin: date) -> list[Times]:
    """Sentences where the owner restricts when calls may happen. Anything without a readable time is ignored here and stays in the written rules."""
    out = []
    for x in texts:
        for s in re.split(r"(?<=[.!?])\s+|\n+", x):
            if CALLS.search(s) and LIMIT.search(s) and "pilot" not in s.lower():
                if t := read_times(s, today, origin):
                    out.append(t)
    return out


def choose(raw: list[str], want: Times, limits: list[Times], today: int, origin: date) -> tuple[list[str], list[str]]:
    """(slots inside everybody's limits, all slots the owner could still take), both in real time order."""
    all_ = sorted((parse_slot(x, origin) for x in raw), key=order)
    can = [s for s in all_ if (s.day is None or s.day >= today) and all(l.fits(s, origin) for l in limits)]
    return [s.raw for s in can if want.fits(s, origin)], [s.raw for s in can]


def day_of(v: str, origin: str) -> tuple[int, date]:
    a, b = (datetime.fromisoformat(x.replace("Z", "+00:00")) for x in (v, origin))
    return (a.date() - b.date()).days, b.date()
