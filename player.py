"""
nouPix Player mode: a permanent installation that runs by itself (noupix.py --player FOLDER).

The folder holds one show and its schedule:

    show.noupix or show.noupixpkg   the show, only ever read
    schedule.csv                    the rules, also the format for import and export
    schedule.good.csv               the last schedule that could be used, kept by nouPix
    logs/presets-<year>.csv         every preset change

The bridge decides what should play, from the rules and this computer's clock, every second and from nothing else:
no timers and no remembered state, so a power cut, a clock set right late or daylight saving can't leave the wrong
preset on. The page plays it (js/player.js) and says so; only then is it logged. A status page on the network
(status.html, default port 8090) shows it on a phone and can change nothing.

Python 3.8+ and the standard library only, as noupix.py.
"""

import csv
import datetime as dt
import functools
import hashlib
import io
import json
import os
import re
import socket
import threading
import time

import recording

COLUMNS = ["rule", "start", "end", "preset", "on", "off", "note"]
OFF = "OFF"
NIGHTS = 30             # how many nights an import shows before it replaces the schedule
LOOK_AHEAD = 400        # days searched for the next change
JUMP = 5.0              # seconds the clock may stray from the time that passed before it counts as set anew
STALLED = 20.0          # seconds without frames from a window that sent some before it is asked to reload
SHOW_NAMES = ("show.noupix", "show.noupixpkg")


# --------------------------------------------------------------------------- dates

def nth_weekday(y, m, weekday, n):
    """The nth Monday (0) … Sunday (6) of a month; n = -1 for the last."""
    if n > 0:
        first = dt.date(y, m, 1)
        return first + dt.timedelta((weekday - first.weekday()) % 7 + 7 * (n - 1))
    last = (dt.date(y, 12, 31) if m == 12 else dt.date(y, m + 1, 1) - dt.timedelta(1))
    return last - dt.timedelta((last.weekday() - weekday) % 7)


def easter(y):
    """Western Easter Sunday (the Gregorian computus)."""
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    n = h + l - 7 * m + 114
    return dt.date(y, n // 31, n % 31 + 1)


HOLIDAYS = {
    "new-year": lambda y: dt.date(y, 1, 1),
    "mlk-day": lambda y: nth_weekday(y, 1, 0, 3),
    "valentines-day": lambda y: dt.date(y, 2, 14),
    "presidents-day": lambda y: nth_weekday(y, 2, 0, 3),
    "st-patricks-day": lambda y: dt.date(y, 3, 17),
    "easter": easter,
    "mothers-day": lambda y: nth_weekday(y, 5, 6, 2),
    "memorial-day": lambda y: nth_weekday(y, 5, 0, -1),
    "juneteenth": lambda y: dt.date(y, 6, 19),
    "fathers-day": lambda y: nth_weekday(y, 6, 6, 3),
    "july-4": lambda y: dt.date(y, 7, 4),
    "labor-day": lambda y: nth_weekday(y, 9, 0, 1),
    "indigenous-peoples-day": lambda y: nth_weekday(y, 10, 0, 2),
    "halloween": lambda y: dt.date(y, 10, 31),
    "veterans-day": lambda y: dt.date(y, 11, 11),
    "thanksgiving": lambda y: nth_weekday(y, 11, 3, 4),
    "christmas-eve": lambda y: dt.date(y, 12, 24),
    "christmas": lambda y: dt.date(y, 12, 25),
    "new-years-eve": lambda y: dt.date(y, 12, 31),
}


class Day:
    """A date as a rule gives it: one day (2027-02-01), or one every year (*-12-01, thanksgiving, easter-2)."""

    def __init__(self, text):
        t = text.strip()
        self.date = self.month = self.holiday = None
        self.shift = 0
        m = re.match(r"^\*-(\d{1,2})-(\d{1,2})$", t)
        if m:
            self.month, self.day = int(m.group(1)), int(m.group(2))
            try:
                dt.date(2024, self.month, self.day)   # a leap year: February 29 is a day
            except ValueError:
                raise ValueError("“%s” is not a day of the year" % t)
            return
        m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", t)
        us = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})$", t)   # as Excel writes it back in the US
        if m or us:
            y, mo, d = (m.groups() if m else (us.group(3), us.group(1), us.group(2)))
            y = int(y) + (2000 if len(y) == 2 else 0)
            try:
                self.date = dt.date(y, int(mo), int(d))
            except ValueError:
                raise ValueError("“%s” is not a date" % t)
            if not 2000 <= y <= 2200:
                raise ValueError("“%s” is not a year this schedule can use" % t)
            return
        name, shift = t.lower(), 0
        if name not in HOLIDAYS:   # (july-4 is a name, not July less 4 days)
            m = re.match(r"^(.*?)\s*([+-]\d{1,3})$", name)
            if m:
                name, shift = m.group(1), int(m.group(2))
        if name not in HOLIDAYS:
            raise ValueError("“%s” is not a date. Use 2027-02-01, *-12-01 for every year, or a holiday: %s" % (t, ", ".join(HOLIDAYS)))
        self.holiday, self.shift = name, shift

    @property
    def yearly(self):
        return self.date is None

    def text(self):
        if self.date:
            return self.date.isoformat()
        return "*-%02d-%02d" % (self.month, self.day) if self.month else self.holiday + ("%+d" % self.shift if self.shift else "")

    def in_year(self, y):
        if self.date:
            return self.date
        if self.holiday:
            return HOLIDAYS[self.holiday](y) + dt.timedelta(self.shift)
        if (self.month, self.day) == (2, 29):
            return dt.date(y, 3, 1) - dt.timedelta(1)   # the last day of February
        return dt.date(y, self.month, self.day)


def parse_time(text):
    """Minutes after midnight, from 16:30, 16:30:00, 4:30 PM or 4 PM; None when empty."""
    t = text.strip()
    if not t:
        return None
    t = re.sub(r"^(\d{1,2})(?=\s*[AaPp]\.?[Mm]?\.?$)", r"\1:00", t)
    m = re.match(r"^(\d{1,2}):(\d{2})(?::\d{2})?\s*([AaPp])?\.?(?:[Mm]\.?)?$", t)
    if m:
        h, mi, ap = int(m.group(1)), int(m.group(2)), (m.group(3) or "").lower()
        if ap and 1 <= h <= 12 and mi < 60:
            return (h % 12 + (12 if ap == "p" else 0)) * 60 + mi
        if not ap and (h < 24 and mi < 60 or (h, mi) == (24, 0)):
            return h % 24 * 60 + mi
    raise ValueError("“%s” is not a time. Use 16:30 or 4:30 PM" % text.strip())


def show_time(minutes):
    return "%02d:%02d" % divmod(minutes, 60)


# --------------------------------------------------------------------------- the rules

class Rule:
    def __init__(self, line, kind, start, end, preset, on, off, note):
        self.line, self.kind, self.start, self.end = line, kind, start, end
        self.preset, self.on, self.off, self.note = preset, on, off, note

    def cells(self):
        """The row as nouPix writes it, under COLUMNS"""
        time_of = lambda t: "" if t is None else show_time(t)
        return [self.kind, self.start.text() if self.start else "", self.end.text() if self.end else "", self.preset, time_of(self.on), time_of(self.off), self.note]

    def covers(self, day):
        return self.kind == "default" or _covers(self, day)

    def label(self):
        return self.note or ("Every day" if self.kind == "default" else "Row %d of the schedule" % self.line)


@functools.lru_cache(maxsize=65536)
def _covers(rule, day):
    if rule.start.date:
        first = rule.start.date
        if not rule.end:
            return day == first
        last = rule.end.date
        if last is None:   # from one date to the next time that day of the year comes
            last = next(d for d in (rule.end.in_year(first.year + i) for i in range(3)) if d >= first)
        return first <= day <= last
    for y in (day.year - 1, day.year, day.year + 1):   # every year; a range may run over New Year
        first = rule.start.in_year(y)
        last = rule.end.in_year(y) if rule.end else first
        if last < first:
            last = rule.end.in_year(y + 1)
        if first <= day <= last:
            return True
    return False


class Schedule:
    """The rules of one schedule. The lowest row that covers a date decides that night; a night belongs to the date it
    starts on, so one that ends at 01:00 is still the evening before's."""

    def __init__(self, rules):
        self.rules = rules
        self.default = next(r for r in rules if r.kind == "default")
        self.others = [r for r in reversed(rules) if r.kind != "default"]

    def rule_for(self, day):
        return next((r for r in self.others if r.covers(day)), self.default)

    def times(self, rule):
        """(on, off) in minutes, a row's empty ones the default's; both 0 is the whole day."""
        on = self.default.on if rule.on is None else rule.on
        off = self.default.off if rule.off is None else rule.off
        return (0 if on is None else on), (0 if off is None else off)

    def night(self, day):
        """(rule, from, to) of the night starting on a date; from and to are None when it is OFF."""
        r = self.rule_for(day)
        if r.preset == OFF:
            return r, None, None
        on, off = self.times(r)
        start = dt.datetime.combine(day, dt.time()) + dt.timedelta(minutes=on)
        end = dt.datetime.combine(day, dt.time()) + dt.timedelta(minutes=off)
        return r, start, end if end > start else end + dt.timedelta(1)

    def at(self, now):
        """What plays at a moment (this computer's wall clock): (preset, why)."""
        for day in (now.date(), now.date() - dt.timedelta(1)):
            r, start, end = self.night(day)
            if start and start <= now < end:
                return r.preset, r.label()
        r = self.rule_for(now.date())
        return OFF, r.label() if r.preset == OFF else "Outside the on and off times"

    def next_change(self, now):
        """(when, preset) of the next change of preset, or None when none comes within LOOK_AHEAD days."""
        current = self.at(now)[0]
        for i in range(-1, LOOK_AHEAD):
            # the moments of this night and the next, in order: a night can run on past the start of the next one
            moments = set()
            for j in (i, i + 1):
                _, start, end = self.night(now.date() + dt.timedelta(j))
                if start:
                    moments |= {start, end}
            for t in sorted(moments):
                if t > now and t.date() <= now.date() + dt.timedelta(i + 1):
                    preset = self.at(t)[0]
                    if preset != current:
                        return t, preset
        return None

    def nights(self, day, n=NIGHTS):
        out = []
        for i in range(n):
            d = day + dt.timedelta(i)
            r, start, _ = self.night(d)
            on, off = self.times(r)
            out.append({"date": d.isoformat(), "preset": r.preset, "on": show_time(on) if start else "", "off": show_time(off) if start else "", "why": r.label(), "line": r.line})
        return out

    def presets(self):
        return list(dict.fromkeys(r.preset for r in self.rules if r.preset != OFF))


def decode(data):
    """A CSV's text: UTF-8, or what Excel on Windows saves without it."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def parse_schedule(text):
    """(Schedule or None, errors): every row that can't be used is told, with its line."""
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    errors, rules, head = [], [], None
    for line, row in enumerate(rows, 1):
        cells = [c.strip() for c in row]
        if not any(cells) or cells[0].startswith("#"):
            continue
        if head is None:
            head = [c.lower() for c in cells]
            lost = [c for c in ("rule", "start", "end", "preset", "on", "off") if c not in head]
            if lost:
                return None, ["Line %d: the first row must name the columns %s. Missing: %s." % (line, ", ".join(COLUMNS), ", ".join(lost))]
            continue
        get = lambda name: cells[head.index(name)] if name in head and head.index(name) < len(cells) else ""
        try:
            kind, preset = get("rule").lower(), get("preset")
            if kind not in ("default", "range", "holiday"):
                raise ValueError("“%s” is not a rule. Use default, range or holiday" % get("rule"))
            if not preset:
                raise ValueError("it names no preset (use OFF for a dark night)")
            if preset.upper() == OFF:
                preset = OFF
            on, off = parse_time(get("on")), parse_time(get("off"))
            start = end = None
            if kind == "default":
                if get("start") or get("end"):
                    raise ValueError("the default has no start or end: it is every day")
                if any(r.kind == "default" for r in rules):
                    raise ValueError("there is a default already")
                if (on is None) != (off is None):
                    raise ValueError("the default needs both an on and an off time, or neither for all day")
            else:
                if not get("start"):
                    raise ValueError("it has no start")
                start = Day(get("start"))
                end = Day(get("end")) if get("end") else None
                if kind == "holiday" and not start.holiday:
                    raise ValueError("a holiday row starts with a holiday's name; use range for dates")
                if end and start.yearly and not end.yearly:
                    raise ValueError("it starts every year but ends on one date: give the start its year")
                if end and start.date and end.date and end.date < start.date:
                    raise ValueError("it ends before it starts")
            rules.append(Rule(line, kind, start, end, preset, on, off, get("note")))
        except ValueError as e:
            errors.append("Line %d: %s." % (line, e))
    if head is None:
        errors.append("The file is empty.")
    elif not errors and not any(r.kind == "default" for r in rules):
        errors.append("There is no default row: the preset for every day no other row covers.")
    if not errors:
        d = next(r for r in rules if r.kind == "default")
        if d.on is None:   # a row can't take the missing one from a default that is on all day
            errors = ["Line %d: it needs both an on and an off time, because the default has none." % r.line for r in rules if (r.on is None) != (r.off is None)]
    return (None, errors) if errors else (Schedule(rules), [])


# --------------------------------------------------------------------------- the editor (js/schedule.js)

def edit_rows(text):
    """A schedule that can be used, as the editor takes it: {"rows", "tail"}. A row has its cells by column, and "above":
    the comment lines over it, so saving keeps them. "tail" is the comments after the last one."""
    schedule, errors = parse_schedule(text)
    if errors:
        raise ValueError(errors[0])
    by_line, rows, above = {r.line: r for r in schedule.rules}, [], []
    for line, cells in enumerate(csv.reader(io.StringIO(text.lstrip("\ufeff"))), 1):
        if line in by_line:
            rows.append(dict(zip(COLUMNS, by_line[line].cells()), above=above))
            above = []
        elif cells and cells[0].strip().startswith("#"):
            above.append(cells)
    return {"rows": rows, "tail": above}


def read_rows(rows):
    """(Schedule or None, errors) of the editor's rows; an error is {"row": its number from 0, "text"}."""
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ValueError("there are no rows")
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(COLUMNS)
    for r in rows:
        w.writerow([" ".join(str(r.get(c) or "").split()) for c in COLUMNS])
    schedule, errors = parse_schedule(out.getvalue())
    found = []
    for e in errors:
        m = re.match(r"^Line (\d+): (.*)$", e)
        t = m.group(2) if m else e
        found.append({"row": int(m.group(1)) - 2 if m else None, "text": t[:1].upper() + t[1:]})
    return schedule, found


def write_rows(schedule, rows, tail):
    """The text of schedule.csv for a schedule read_rows made of these rows, with their comments"""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")

    def comments(lines):
        for c in lines if isinstance(lines, list) else []:
            if isinstance(c, list) and c and str(c[0]).strip().startswith("#"):
                w.writerow([str(x) for x in c])
    w.writerow(COLUMNS)
    for rule, r in zip(schedule.rules, rows):
        comments(r.get("above"))
        w.writerow(rule.cells())
    comments(tail)
    return out.getvalue()


# --------------------------------------------------------------------------- the clock

def wall_time(ts):
    """This computer's wall clock at a timestamp. The hour that comes twice when daylight saving ends counts once: the
    second time round it stays where the first one ended, so what went off at 01:30 doesn't come on again at 01:00."""
    now = dt.datetime.fromtimestamp(ts)
    if now.fold:
        t = ts
        while dt.datetime.fromtimestamp(t).fold:
            t += 60
        end = dt.datetime.fromtimestamp(t).replace(second=0, microsecond=0)
        return end - dt.timedelta(seconds=1)
    return now


def clock():
    """The time now. NOUPIX_CLOCK_FILE names a file with seconds to add to it (the tests set the clock with it)."""
    fn = os.environ.get("NOUPIX_CLOCK_FILE")
    if fn:
        try:
            with open(fn) as f:
                return time.time() + float(f.read() or 0)
        except (OSError, ValueError):
            pass
    return time.time()


def write_whole(fn, data):
    """A file replaced whole or not at all, also when the power goes."""
    tmp = fn + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, fn)


# --------------------------------------------------------------------------- the player

class Player:
    def __init__(self, folder, art, read_package, log=print):
        self.folder = os.path.abspath(os.path.expanduser(folder))
        self.art, self.read_package, self.log = art, read_package, log
        self.lock = threading.RLock()
        self.windows = set()       # the pages that asked for the show
        self.show = self.show_key = None
        self.chose_for = None
        self.show_error, self.show_tried = "The show has not been read yet.", -1e9
        self.schedule, self.schedule_errors, self.schedule_stamp = None, [], None
        self.want, self.why, self.reason, self.seq = None, "", "start", 0
        self.playing, self.missing, self.since = None, None, None
        self.logged = self.log_error = None
        self.next_key = self.next_found = None
        self.offset = None         # the clock less the time since the computer started, to notice it being set
        self.frames, self.frames_at, self.fps, self.fps_at = 0, None, 0.0, (0, time.monotonic())
        self.errors, self.errors_at = 0, -1e9
        self.media_gone, self.no_gpu = [], False
        self.asked_reload = -1e9
        self.status_error = "The status page has not started yet."
        self.status_port = 0
        self.quit = None           # stops the program; the bridge sets it (noupix.py)
        # recordings (recording.py): one named as a preset plays in its place, by the bridge itself
        self.shelf = recording.Shelf(self.path("recordings"), log)
        self.playback = art.playback = recording.Playback(art, self.picture, log)
        self.rec = self.rec_name = None
        self.broken, self.stale = set(), False

    def path(self, *names):
        return os.path.join(self.folder, *names)

    # ---- the show
    def find_show(self):
        for n in SHOW_NAMES:
            if os.path.isfile(self.path(n)):
                return self.path(n)
        try:
            found = sorted(n for n in os.listdir(self.folder) if n.lower().endswith((".noupix", ".noupixpkg")) and not n.startswith("."))
        except OSError as e:
            raise ValueError("The player folder can't be read: %s (%s)." % (self.folder, e.strerror or e))
        if len(found) == 1:
            return self.path(found[0])
        raise ValueError("There is no show.noupix or show.noupixpkg in %s." % self.folder if not found else
                         "There are several shows in %s. Name the one to play show.noupix or show.noupixpkg." % self.folder)

    def read_show(self):
        """Reads the show once; until that works (a disk that mounts late) it is tried again every 5 seconds."""
        if self.show or time.monotonic() - self.show_tried < 5:
            return
        self.show_tried = time.monotonic()
        try:
            fn = self.find_show()
            if fn.lower().endswith(".noupixpkg"):
                p = self.read_package(fn)["project"]
            else:
                with open(fn, "r", encoding="utf-8") as f:
                    p = json.load(f)
            if not isinstance(p, dict) or not isinstance(p.get("fixtures"), list):
                raise ValueError("%s is not a nouPix project." % os.path.basename(fn))
        except (OSError, ValueError, KeyError) as e:
            if str(e) != self.show_error:
                self.log("Player: %s" % e)
            self.show_error = str(e)
            return
        with self.lock:
            self.show, self.show_error = p, None
            self.show_key = hashlib.sha1(json.dumps(p, sort_keys=True).encode()).hexdigest()
        self.log("Player: opened %s." % os.path.basename(fn))
        self.tell(self.show_message())

    def show_presets(self):
        """The names a schedule can use: the show's, and the recordings'"""
        seen = {}
        for n in self.show_scenes() + self.shelf.names():
            seen.setdefault(n.lower(), n)
        return list(seen.values())

    def show_scenes(self):
        """Every zone's scenes, and its playlists with something in them"""
        names = []
        for z in (self.show or {}).get("zones") or []:
            if isinstance(z, dict):
                names += [s.get("name") for s in z.get("scenes") or [] if isinstance(s, dict)]
                names += [s.get("name") for s in z.get("playlists") or [] if isinstance(s, dict) and s.get("steps")]
        return list(dict.fromkeys(n.strip() for n in names if isinstance(n, str) and n.strip()))

    def unknown(self, schedule):
        if not self.show:
            return []
        known = {n.lower() for n in self.show_presets()}
        return [p for p in schedule.presets() if p.lower() not in known]

    # ---- the schedule
    def read_schedule(self):
        """Reads schedule.csv when it changed. One that can't be used leaves the last good one in charge."""
        fn, good = self.path("schedule.csv"), self.path("schedule.good.csv")
        try:
            st = os.stat(fn)
            stamp = (st.st_mtime_ns, st.st_size)
        except OSError:
            stamp = "none"
        if stamp == self.schedule_stamp:
            return False
        try:
            with open(fn, "rb") as f:
                data = f.read()
            schedule, errors = parse_schedule(decode(data))
        except (OSError, csv.Error) as e:
            schedule, data = None, b""
            if stamp == "none":
                errors = ["There is no schedule.csv in %s." % self.folder]
            else:   # there, but held by another program for a moment: read again on the next tick
                errors, stamp = ["schedule.csv can't be read (%s)." % e], self.schedule_stamp
        self.schedule_stamp = stamp
        if schedule:
            try:
                with open(good, "rb") as f:
                    same = f.read() == data
            except OSError:
                same = False
            if not same:
                try:
                    write_whole(good, data)
                except OSError as e:
                    self.log("Player: could not keep schedule.good.csv: %s" % e)
        elif not self.schedule:
            try:
                with open(good, "rb") as f:
                    schedule = parse_schedule(decode(f.read()))[0]
            except OSError:
                pass
        if errors != self.schedule_errors:
            for e in errors:
                self.log("Player: schedule.csv: %s" % e)
        with self.lock:
            self.schedule_errors = errors
            if schedule:
                self.schedule, self.next_key = schedule, None
        return True

    def check(self, data):
        """What an import would do: its errors, or the nights ahead."""
        text = decode(data)
        schedule, errors = parse_schedule(text)
        if errors:
            return {"ok": False, "errors": errors}
        return {"ok": True, "unknown": self.unknown(schedule), "csv": text,
                "nights": schedule.nights(wall_time(clock()).date())}

    def replace(self, data):
        r = self.check(data)
        if r["ok"]:
            write_whole(self.path("schedule.csv"), r["csv"].encode("utf-8"))
            self.tick()
        return r

    def export(self):
        """The schedule in charge, as it was written"""
        for n in ("schedule.good.csv", "schedule.csv"):
            try:
                with open(self.path(n), "rb") as f:
                    return f.read()
            except OSError:
                pass
        return (",".join(COLUMNS) + "\n").encode()

    # ---- the editor
    def revision(self):
        """schedule.csv as it is now, to notice it changed by hand while the editor was open"""
        try:
            with open(self.path("schedule.csv"), "rb") as f:
                return hashlib.sha1(f.read()).hexdigest()
        except OSError:
            return "none"

    def edit(self):
        """What the editor opens with: the schedule in charge, or an empty default when there is none"""
        with self.lock:
            self.tick()
            found = edit_rows(decode(self.export())) if self.schedule else {"rows": [dict(dict.fromkeys(COLUMNS, ""), rule="default")], "tail": []}
            return dict(found, revision=self.revision(), broken=bool(self.schedule_errors), presets=self.show_presets(),
                        show=bool(self.show), holidays=list(HOLIDAYS), today=wall_time(clock()).date().isoformat())

    def preview(self, m):
        """The 42 nights from a date under the editor's rows, and the next night each row decides"""
        schedule, errors = read_rows(m.get("rows"))
        if errors:
            return {"ok": False, "errors": errors}
        first = dt.date.fromisoformat(str(m.get("from")))
        today = wall_time(clock()).date()
        upcoming = {}
        for i in range(LOOK_AHEAD):
            d = today + dt.timedelta(i)
            upcoming.setdefault(schedule.rule_for(d).line - 2, d.isoformat())
        nights = schedule.nights(first, 42)
        for n in nights:
            n["row"] = n.pop("line") - 2
        return {"ok": True, "nights": nights, "next": [upcoming.get(i) for i in range(len(schedule.rules))]}

    def save(self, m):
        schedule, errors = read_rows(m.get("rows"))
        if errors:
            return {"ok": False, "errors": errors}
        with self.lock:
            if not m.get("over") and m.get("revision") != self.revision():
                return {"ok": False, "changed": True, "errors": []}
            write_whole(self.path("schedule.csv"), write_rows(schedule, m["rows"], m.get("tail")).encode("utf-8"))
            self.tick()
        return {"ok": True}

    # ---- what plays
    def tick(self):
        with self.lock:
            ts, mono = clock(), time.monotonic()
            jumped = self.offset is not None and abs(ts - mono - self.offset) > JUMP
            self.offset = ts - mono
            edited = self.read_schedule()
            now = wall_time(ts)
            want, why = self.schedule.at(now) if self.schedule else (OFF, "No schedule")
            self.why = why
            shelf, failed = self.shelf.look(), self.playback.error
            if failed:   # it can't be read: the preset plays live until the file is another one
                self.broken.add((failed, self.shelf.files.get(failed, (None,))[0]))
                self.playback.error = self.rec = None
            if want != self.want or shelf or failed or self.show_key != self.chose_for:
                if want != self.want:
                    self.reason = "start" if self.want is None else "schedule edited" if edited else "clock changed" if jumped else "schedule"
                elif failed:
                    self.reason = "recording stopped"
                elif shelf:
                    self.reason = "recordings changed"
                changed, self.want, self.chose_for = want != self.want, want, self.show_key
                self.choose(changed)
            self.measure(mono)

    def recorded(self, name):
        r = self.shelf.get(name)
        return r if r and (r.fn, self.shelf.files[r.fn][0]) not in self.broken else None

    def choose(self, changed):
        """The preset wanted: its recording if there is one, else live in the window. One that is in neither: the
        default's. Off after a recording is the bridge's too, so the lights go dark with no window there."""
        want, missing, rec, dark = self.want, None, None, False
        if want == OFF:
            rec, dark = self.rec or (next((r for _, r in self.shelf.files.values()), None) if not self.live_windows() else None), True
            if rec and rec.fn not in self.shelf.files:
                rec = None
        else:
            rec = self.recorded(want)
            if not rec and self.show and want.lower() not in {n.lower() for n in self.show_scenes()}:
                fallback = self.schedule.default.preset if self.schedule else OFF
                rec = self.recorded(fallback) if fallback != OFF else None
                if rec:
                    want, missing = fallback, self.want
        name = (want, dark) if rec else None
        if not changed and rec is self.rec and name == self.rec_name:
            return
        was, self.rec, self.rec_name = self.rec, rec, name
        self.seq += 1
        if rec or was:
            self.playback.play(rec, dark)
        self.tell(self.map_message())
        self.tell(self.play_message())
        if rec:
            self.stale = False
            self.played(want, missing)

    def map_message(self):
        """What the window needs to show a recording: where each fixture's pixels are in a frame"""
        r = self.rec
        return {"t": "player", "op": "recording", "patch": r.header.get("patch"), "fixtures": r.header.get("fixtures")} if r else {"t": "player", "op": "recording", "fixtures": None}

    def picture(self, raw):
        for w in list(self.windows):
            if w.alive:
                w.send(b"NPXR" + raw, 2)

    def measure(self, mono):
        frames, errors = self.art.frames, self.art.errors
        if frames != self.frames:
            self.frames, self.frames_at = frames, mono
        if errors != self.errors:
            self.errors, self.errors_at = errors, mono
        f0, t0 = self.fps_at
        if mono - t0 >= 2:
            self.fps, self.fps_at = (frames - f0) / (mono - t0), (frames, mono)
        # a page that hangs still answers the bridge's pings (the browser does): the app is asked to load it again
        if self.frames_at and mono - self.frames_at > STALLED and mono - self.asked_reload > 60 and self.live_windows():
            self.asked_reload = mono
            self.log("Player: the window stopped sending frames.")
            print("PLAYER-RELOAD", flush=True)

    def run(self):
        while True:
            for step in (self.read_show, self.tick):
                try:
                    step()
                except Exception as e:   # whatever is wrong with a file, the schedule goes on
                    self.log("Player: %s: %s" % (type(e).__name__, e))
            time.sleep(0.5)

    # ---- the page
    def live_windows(self):
        self.windows = {w for w in self.windows if w.alive}
        return self.windows

    def tell(self, msg):
        for w in list(self.live_windows()):
            w.send_json(msg)

    def show_message(self):
        return {"t": "player", "op": "show", "key": self.show_key, "project": self.show}

    def play_message(self):
        fallback = self.schedule.default.preset if self.schedule else OFF
        return {"t": "player", "op": "play", "seq": self.seq, "preset": self.want, "fallback": fallback, "recorded": bool(self.rec)}

    def message(self, ws, msg):
        op = msg.get("op")
        with self.lock:
            if op == "ready":
                self.windows.add(ws)
                if self.show and msg.get("have") != self.show_key:
                    ws.send_json(self.show_message())
                if self.want is not None:
                    ws.send_json(self.map_message())
                    ws.send_json(self.play_message())
            elif op == "playing" and msg.get("seq") == self.seq and not self.rec:
                self.played(str(msg.get("playing")), str(msg["missing"]) if msg.get("missing") else None)
            elif op == "report":
                gone = msg.get("media")
                self.media_gone = [str(n) for n in gone[:20]] if isinstance(gone, list) else []
                self.no_gpu, self.stale = msg.get("gpu") is False, msg.get("stale") is True

    def played(self, playing, missing):
        if (playing, missing) == (self.playing, self.missing):
            return
        was, self.playing, self.missing = self.playing, playing, missing
        self.since = wall_time(clock())
        self.write_log(was or "", playing, self.why, self.reason + ("; %s is not in the show" % missing if missing else ""))

    def write_log(self, was, now, rule, reason):
        t = dt.datetime.fromtimestamp(clock()).astimezone()
        fn = self.path("logs", "presets-%d.csv" % t.year)
        try:
            os.makedirs(os.path.dirname(fn), exist_ok=True)
            with open(fn, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f, lineterminator="\n")
                if f.tell() == 0:
                    w.writerow(["time", "from", "to", "rule", "reason"])
                w.writerow([t.isoformat(timespec="seconds"), was, now, rule, reason])
                f.flush()
                os.fsync(f.fileno())
            self.log_error = None
        except OSError as e:
            self.log_error = "The log can't be written (%s)." % (e.strerror or e)
            self.log("Player: %s" % self.log_error)

    # ---- the status
    def next_change(self, now):
        """Worked out once a minute, or when the schedule changes"""
        key = now.replace(second=0, microsecond=0)
        if self.next_key != key:
            self.next_key, self.next_found = key, self.schedule.next_change(now) if self.schedule else None
        return self.next_found if not self.next_found or self.next_found[0] > now else self.schedule.next_change(now)

    def status(self, version=""):
        with self.lock:
            mono, now = time.monotonic(), wall_time(clock())
            sending = self.frames_at is not None and mono - self.frames_at < 3
            bad, warn = [], []
            if self.show_error:
                (warn if self.rec else bad).append(self.show_error)
            if not self.schedule:
                bad.append("No schedule can be used, so the lights stay off.")
            elif self.schedule_errors:
                warn.append("The last good schedule is running, because schedule.csv can't be used.")
            warn += self.schedule_errors[:5]
            if not self.live_windows():
                if self.rec:
                    warn.append("The nouPix window is not connected. Recordings play without it.")
                else:
                    bad.append("The nouPix window is not connected.")
            elif self.rec and not sending:
                bad.append("No frames are going out.")
            elif self.rec:
                if self.stale:
                    warn.append("The show's patch or layout changed since “%s” was recorded. Record it again." % self.rec.name)
            elif self.no_gpu:
                bad.append("This computer's graphics can't draw the show (no WebGL).")
            elif self.show and not sending:
                bad.append("No frames are going out.")
            if self.missing:
                bad.append("“%s” is not in the show, so %s plays." % (self.missing, "nothing" if self.playing == OFF else "“%s”" % self.playing))
            elif self.schedule:
                lost = self.unknown(self.schedule)
                if lost:
                    warn.append("Not in the show: %s." % ", ".join(lost))
            if mono - self.errors_at < 60:
                warn.append("Some packets could not be sent: %s" % (self.art.last_error or "unknown error"))
            warn += self.shelf.errors()
            if self.broken:
                warn.append("Can't be read, so it plays live: %s." % ", ".join(os.path.basename(fn) for fn, _ in self.broken))
            if self.media_gone:
                warn.append("Media missing: %s." % ", ".join(self.media_gone))
            warn += [e for e in (self.log_error, self.status_error) if e]
            nxt = self.next_change(now)
            return {
                "version": version, "show": (self.show or {}).get("name") or "", "now": now.isoformat(timespec="seconds"),
                "preset": self.playing, "why": self.why, "recorded": bool(self.rec and not self.playback.dark), "since": self.since.isoformat(timespec="seconds") if self.since else None,
                "next": {"at": nxt[0].isoformat(timespec="seconds"), "preset": nxt[1]} if nxt else None,
                "output": {"sending": sending, "fps": round(self.fps, 1) if sending else 0},
                "level": "bad" if bad else "warn" if warn else "ok", "problems": bad + warn,
            }


# --------------------------------------------------------------------------- the web pages

STATUS_FILES = re.compile(r"^/(?:css/(?:fonts|player)\.css|css/[A-Za-z0-9_-]+\.woff2|js/status\.js)$")


def local_get(handler, player, path, version):
    """The local server's part: what the window asks for. True when it answered."""
    if path == "/status.json":
        handler.reply_json(200, player.status(version))
    elif path == "/player/edit":
        handler.reply_json(200, player.edit())
    elif path == "/player/schedule.csv":
        body = player.export()
        handler.send_response(200)
        handler.send_header("Content-Type", "text/csv; charset=utf-8")
        handler.send_header("Content-Disposition", 'attachment; filename="schedule.csv"')
        handler.send_header("Content-Length", str(len(body)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(body)
    else:
        return False
    return True


def local_post(handler, player, path, length):
    """An import, checked or put in charge, the editor's preview and save, and Quit player. Only from this computer's own window."""
    if path not in ("/player/check", "/player/schedule", "/player/preview", "/player/save", "/player/quit"):
        return False
    if length > 1 << 20:
        handler.reply_json(400, {"ok": False, "errors": ["That file is too large for a schedule."]})
        handler.close_connection = True
        return True
    data = handler.rfile.read(length)
    if path == "/player/quit":
        handler.reply_json(200, {"ok": True})
        player.log("Player: stopped from its own screen.")
        threading.Timer(1.0, player.quit).start()   # the window has its answer and is gone first
        return True
    try:
        if path in ("/player/preview", "/player/save"):
            m = json.loads(data.decode("utf-8"))
            if not isinstance(m, dict):
                raise ValueError("there are no rows")
            r = player.preview(m) if path == "/player/preview" else player.save(m)
        else:
            r = player.check(data) if path == "/player/check" else player.replace(data)
        handler.reply_json(200, r)
    except (OSError, ValueError, OverflowError, csv.Error) as e:
        handler.reply_json(400, {"ok": False, "errors": ["That didn't work: %s" % e]})
    return True


def status_server(player, port, base_handler, server_class, static_types, here, version, urls):
    """The status page on the network: read only, nothing else of nouPix is reachable there. A port that isn't free is
    tried again, as another program may let go of it."""

    class StatusHandler(base_handler):
        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/":
                return self.send_file(os.path.join(here, "status.html"), "text/html; charset=utf-8")
            if path == "/status.json":
                return self.reply_json(200, player.status(version))
            if path == "/favicon.ico":
                return self.send_file(os.path.join(here, "icons", "noupix.ico"), "image/x-icon")
            if STATUS_FILES.match(path):
                return self.send_file(os.path.join(here, *path[1:].split("/")), static_types[path.rsplit(".", 1)[1]])
            self.send_error(404)

        def do_HEAD(self):
            self.send_error(404)

        def do_POST(self):
            self.send_error(404)

    def serve():
        while True:
            try:
                srv = server_class(("0.0.0.0", port), StatusHandler)
            except (OSError, socket.error) as e:
                if not player.status_error or "free" not in player.status_error:
                    player.log("Player: the status page's port %d is not free (%s); trying again." % (port, e.strerror or e))
                player.status_error = "Port %d is not free, so phones can't open the status page." % port
                time.sleep(10)
                continue
            player.status_error, player.status_port = None, port
            player.log("Player: status page at %s" % ", ".join(urls(port)))
            srv.serve_forever(poll_interval=0.5)
            return
    threading.Thread(target=serve, daemon=True).start()
