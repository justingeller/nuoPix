# Player mode's schedule (player.py), with no bridge and no browser: the dates and holidays, which row decides a night,
# nights past midnight, OFF, the next change, what is refused and how it is told, Excel's way of writing it back,
# and the clock when daylight saving starts and ends.
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import datetime as dt
import player as P
fails = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("  " + str(detail)[:400] if detail != "" else ""), flush=True); ok or fails.append(name)
HEAD = "rule,start,end,preset,on,off,note\n"
def sched(body):
    s, e = P.parse_schedule(HEAD + body)
    assert s, e
    return s
at = lambda s, t: s.at(dt.datetime.fromisoformat(t))[0]
nxt = lambda s, t: (lambda r: r and (r[0].isoformat(timespec="minutes"), r[1]))(s.next_change(dt.datetime.fromisoformat(t)))
errs = lambda body, head=HEAD: P.parse_schedule(head + body)[1]

H = {k: [f(y).isoformat()[5:] for y in (2026, 2027, 2028)] for k, f in P.HOLIDAYS.items()}
check("holidays fall on their days", H["thanksgiving"] == ["11-26", "11-25", "11-23"] and H["easter"] == ["04-05", "03-28", "04-16"] and H["memorial-day"] == ["05-25", "05-31", "05-29"]
      and H["labor-day"] == ["09-07", "09-06", "09-04"] and H["mlk-day"] == ["01-19", "01-18", "01-17"] and H["presidents-day"] == ["02-16", "02-15", "02-21"]
      and H["mothers-day"] == ["05-10", "05-09", "05-14"] and H["fathers-day"] == ["06-21", "06-20", "06-18"] and H["indigenous-peoples-day"] == ["10-12", "10-11", "10-09"], H)

s = P.parse_schedule(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples", "schedule.csv"), encoding="utf-8").read())[0]
check("the example schedule is one", s is not None)
check("the default, between its on and off times", [at(s, "2027-03-10T" + t) for t in ("16:29:59", "16:30", "22:59:59", "23:00")] == ["OFF", "Warm White", "Warm White", "OFF"])
check("a range every year, with its own times", [at(s, f"{y}-12-01T16:00") for y in (2026, 2027, 2035)] == ["Holiday"] * 3 and at(s, "2026-12-27T16:15") == "OFF" and at(s, "2026-12-27T17:00") == "Warm White")
check("a night past midnight is the evening before's", at(s, "2026-12-27T00:29") == "Holiday" and at(s, "2026-12-27T00:30") == "OFF" and at(s, "2026-12-01T00:10") == "OFF")
check("a holiday, until 01:00 the day after", [at(s, t) for t in ("2027-07-04T19:59", "2027-07-04T20:00", "2027-07-05T00:59", "2027-07-05T01:00")] == ["OFF", "Fireworks", "Fireworks", "OFF"])
check("a holiday and days after it (thanksgiving+1), with the default's times", at(s, "2026-11-26T17:00") == "Warm White" and at(s, "2026-11-27T17:00") == "Winter" and at(s, "2026-11-30T17:00") == "Winter" and at(s, "2026-11-27T16:15") == "OFF")
check("OFF nights are dark", at(s, "2027-02-01T18:00") == "OFF" and at(s, "2027-02-05T18:00") == "OFF" and at(s, "2027-02-06T18:00") == "Warm White")
check("the next change: on, off, over a midnight, over OFF nights", nxt(s, "2027-03-10T12:00") == ("2027-03-10T16:30", "Warm White") and nxt(s, "2027-03-10T16:30") == ("2027-03-10T23:00", "OFF")
      and nxt(s, "2026-12-24T20:00") == ("2026-12-25T00:30", "OFF") and nxt(s, "2027-01-31T23:30") == ("2027-02-06T16:30", "Warm White"), nxt(s, "2027-01-31T23:30"))

s = sched("default,,,A,18:00,22:00,\nrange,*-12-20,*-01-05,B,,,\nrange,2026-12-31,2027-01-01,C,18:00,02:00,\n")
check("a yearly range over New Year", [at(s, f"{d}T19:00") for d in ("2025-12-19", "2025-12-20", "2026-01-05", "2026-01-06", "2027-12-31")] == ["A", "B", "B", "A", "B"])
check("the lowest row wins", at(s, "2026-12-31T19:00") == "C" and at(s, "2027-01-02T01:00") == "C" and at(s, "2026-12-30T19:00") == "B")
s = sched("default,,,A,,,\nrange,*-02-29,,B,,,\nrange,2026-12-20,*-01-05,C,,,\n")
check("a default with no times is all day", at(s, "2027-06-01T00:00") == "A" and at(s, "2027-06-01T23:59:59") == "A" and nxt(s, "2027-06-01T12:00") == ("2028-02-29T00:00", "B"), nxt(s, "2027-06-01T12:00"))
check("February 29 is the 28th in other years", at(s, "2027-02-28T12:00") == "B" and at(s, "2028-02-28T12:00") == "A" and at(s, "2028-02-29T12:00") == "B")
check("from one date to the next 5 January, once", at(s, "2026-12-20T12:00") == "C" and at(s, "2027-01-05T12:00") == "C" and at(s, "2027-01-06T12:00") == "A" and at(s, "2027-12-25T12:00") == "A")
check("nothing that changes: no next change", sched("default,,,A,,,\n").next_change(dt.datetime(2027, 1, 1)) is None)
s = sched("default,,,A,16:00,15:00,\nholiday,halloween,,B,14:00,20:00,\n")
check("a night that starts before the last one ended takes over", at(s, "2027-10-31T13:59") == "A" and at(s, "2027-10-31T14:00") == "B" and nxt(s, "2027-10-31T12:00") == ("2027-10-31T14:00", "B"))

s = sched("default,,,A,4:30 PM,11:00 pm,\nrange,2/1/2027,2/5/27,off,,,\nrange,*-12-01,*-12-02,B,16:00:00,24:00,\n")
check("as Excel writes it back: 2/1/2027, 4:30 PM, 16:00:00", at(s, "2027-03-01T16:30") == "A" and at(s, "2027-02-03T18:00") == "OFF" and at(s, "2027-12-01T23:59") == "B" and at(s, "2027-12-02T00:00") == "OFF")
check("Excel's UTF-8 mark, and Windows' own letters", P.parse_schedule(P.decode(("﻿" + HEAD + "default,,,Été,,,\n").encode("utf-8")))[0].default.preset == "Été"
      and P.parse_schedule(P.decode((HEAD + "default,,,Été,,,\n").encode("cp1252")))[0].default.preset == "Été")
for name, body, word in [("no default", "range,*-12-01,,A,,,\n", "no default"), ("two defaults", "default,,,A,,,\ndefault,,,B,,,\n", "Line 3"), ("a date that isn't", "default,,,A,,,\nrange,2027-02-30,,B,,,\n", "Line 3"),
                         ("a holiday nobody knows", "default,,,A,,,\nholiday,festivus,,B,,,\n", "festivus"), ("25:00", "default,,,A,25:00,23:00,\n", "25:00"), ("no preset", "default,,,,,,\n", "preset"),
                         ("an end before its start", "default,,,A,,,\nrange,2027-03-02,2027-03-01,B,,,\n", "ends before"), ("every year until one date", "default,,,A,,,\nrange,*-03-02,2027-04-01,B,,,\n", "every year"),
                         ("only an on time under a default on all day", "default,,,A,,,\nrange,*-03-02,,B,18:00,,\n", "both"), ("a rule that isn't one", "default,,,A,,,\nuntil,2027-01-01,,B,,,\n", "until")]:
    e = errs(body)
    check(f"refused, saying why: {name}", len(e) == 1 and word in e[0], e)
check("every wrong row is told, not just the first", len(errs("default,,,A,,,\nrange,nope,,B,,,\nrange,*-13-01,,B,,,\n")) == 2)
check("a file that is no schedule, and an empty one", "columns" in P.parse_schedule("a,b\n1,2\n")[1][0] and P.parse_schedule("")[1] != [])

# the editor's rows
mine = "# the hall's\n" + HEAD + "default,,,A,4:30 PM,11 pm,\n# winter,,\nrange,12/1/2026,*-12-26,\"B, b\",,,\"says \"\"hi\"\"\"\nholiday,Thanksgiving+1,,off,,,\nrange,july-4-1,july-4,C,20:00,01:00,\n# the end\n"
r = P.edit_rows(mine); s, e = P.read_rows(r["rows"]); t = P.write_rows(s, r["rows"], r["tail"])
check("the editor's rows: every kind of date, written one way", [[x["start"], x["end"], x["preset"], x["on"], x["off"]] for x in r["rows"]] == [["", "", "A", "16:30", "23:00"], ["2026-12-01", "*-12-26", "B, b", "", ""], ["thanksgiving+1", "", "OFF", "", ""], ["july-4-1", "july-4", "C", "20:00", "01:00"]], r["rows"])
days = [dt.date(2026, 6, 1) + dt.timedelta(i) for i in range(500)]
check("saved, it plays the same and keeps the comments", e == [] and P.edit_rows(t) == {"rows": [dict(x, above=x["above"]) for x in r["rows"]], "tail": r["tail"]} and [P.parse_schedule(t)[0].night(d)[1:] for d in days] == [P.parse_schedule(mine)[0].night(d)[1:] for d in days] and t.count("#") == 3, t)
e = P.read_rows([{"rule": "default", "preset": "A"}, {"rule": "range", "start": "2027-01-01", "preset": "B", "on": "soon", "off": "23:00"}, {"rule": "range", "start": "*-01-01", "preset": "", "note": "a\nb"}])[1]
check("a mistake is told by its row", [x["row"] for x in e] == [1, 2] and "soon" in e[0]["text"] and not e[0]["text"].startswith("Line"), e)
check("4 PM, 11pm and 12 am are times", [P.parse_time(x) for x in ("4 PM", "11pm", "12 am")] == [960, 1380, 0])

if hasattr(time, "tzset"):
    was = os.environ.get("TZ"); os.environ["TZ"] = "America/New_York"; time.tzset()
    utc = lambda *a: dt.datetime(*a, tzinfo=dt.timezone.utc).timestamp()
    s = sched("default,,,A,18:00,01:30,\n")
    on = lambda ts: s.at(P.wall_time(ts))[0]
    # 1 November 2026: 01:00 to 02:00 comes twice (05:00 and 06:00 UTC)
    check("daylight saving ends: off at 01:30 stays off when 01:00 comes again", [on(utc(2026, 11, 1, 5, 29)), on(utc(2026, 11, 1, 5, 30)), on(utc(2026, 11, 1, 6, 5)), on(utc(2026, 11, 1, 6, 59)), on(utc(2026, 11, 1, 7, 1))] == ["A", "OFF", "OFF", "OFF", "OFF"])
    s = sched("default,,,A,18:00,02:30,\n")
    # 14 March 2027: 02:00 to 03:00 doesn't come (07:00 UTC)
    check("daylight saving starts: off at 02:30, a time that doesn't come, is off at 03:00", [on(utc(2027, 3, 14, 6, 59)), on(utc(2027, 3, 14, 7, 0))] == ["A", "OFF"])
    check("and the next evening is on time", on(utc(2027, 3, 14, 21, 59)) == "OFF" and on(utc(2027, 3, 14, 22, 0)) == "A")
    if was is None: del os.environ["TZ"]
    else: os.environ["TZ"] = was
    time.tzset()
print("FAILED:", fails or "none")
