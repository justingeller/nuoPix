# Recordings without a browser (recording.py): the file written and read back, cut short and recovered, damaged; the
# live recorder's even clock (frames late, missing, too many), its exact length, a patch that changes, the limit; .fseq
# read back by the published layout, plain and compressed, controllers chosen, the table of channels; fades; the folder.
import json, os, struct, sys, tempfile, threading, time, zlib
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import recording as R
fails = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("  " + str(detail)[:500] if detail != "" else ""), flush=True); ok or fails.append(name)
def refused(fn):
    try: fn(); return ""
    except (ValueError, OSError) as e: return str(e)
def wait(fn, t=8):
    end = time.time() + t
    while time.time() < end and not fn(): time.sleep(0.02)
    return fn()
tmp = tempfile.mkdtemp()
UNIS = [((127, 0, 0, 1), 0, 512), ((127, 0, 0, 1), 1, 512 | 0x8000), ((127, 0, 0, 2), 0, 30 | 0x4000)]
def page_frame(n, kind=1, unis=UNIS):   # as layoutFrame makes them: every channel n, but the first says which universe
    b = struct.pack("<BBH", kind, 8, len(unis))
    for i, (ip, u, w) in enumerate(unis): b += struct.pack("<4sHH", bytes(ip), u, w) + bytes([i + 1]) + bytes([n % 256]) * 511
    return b
raw = lambda n: b"".join(bytes([i + 1]) + bytes([n % 256]) * (k - 1) for i, k in enumerate((512, 512, 30)))
HEADER = {"name": "Show: one/two", "fps": 40, "controllers": ["Left", "Left", "Roof"], "fixtures": [{"id": "f", "points": [1, 2], "ch": [0]}], "patch": "abc"}

class Win:   # a window's connection
    alive = True
    def __init__(self): self.got = []
    def send_json(self, m): self.got.append(m)
    def end(self): return next((m for m in self.got if m["op"] in ("done", "error", "cancelled")), None)
def record(frames, mode="each", n=0, stop=True, header=HEADER, gap=0):
    rec, w = R.Recorder(lambda *a: None), Win()
    rec.message(w, {"op": "start", "dir": tmp, "mode": mode, "frames": n, "header": header})
    for f in frames: rec.feed(w, f); gap and time.sleep(gap)
    if stop: rec.message(w, {"op": "stop"})
    wait(w.end)
    return rec, w, w.end()

rec, w, d = record([page_frame(i, 2) for i in range(95)])
fn = os.path.join(tmp, "Show- one-two.npxrec")
check("recorded, under a name every system takes", d["op"] == "done" and d["file"] == os.path.basename(fn) and d["frames"] == 95 and os.listdir(tmp) == [d["file"]], d)
r = R.Reader(fn)
check("read back: every frame the same", list(r.all()) == [raw(i) for i in range(95)] and r.frames == 95 and len(r.index) == 3)
check("the universes: addresses, protocols, offsets, controllers", [(u["ip"], u["universe"], u["protocol"], u["channels"], u["offset"], u["controller"]) for u in r.universes] == [("127.0.0.1", 0, "artnet", 512, 0, "Left"), ("127.0.0.1", 1, "sacn", 512, 512, "Left"), ("127.0.0.2", 0, "ddp", 30, 1024, "Roof")], r.universes)
check("the pixel map, frame rate, name and patch", r.header["fixtures"] == HEADER["fixtures"] and r.fps == 40 and r.name == "Show: one/two" and r.header["patch"] == "abc")
rec, w, d = record([page_frame(i) for i in range(10)])
check("a rendered recording takes only the frames made for it", d["op"] == "error" and "no frames" in d["msg"] and R.Reader(fn).frames == 95, d)

# cut short
data = open(fn, "rb").read(); part = os.path.join(tmp, "Cut.npxrec.part")
open(part, "wb").write(data[:40].replace(data[20:40], bytes(20)) + data[40:r.index[2][0] + 5])
c = R.Reader(part)
check("cut short: whole up to its last block, and said so", c.frames == 80 and not c.whole and R.listed(tmp)[0]["whole"] is False, c.about())
out = R.recover(part)
check("recovered", out.endswith("Cut.npxrec") and not os.path.exists(part) and R.Reader(out).whole and list(R.Reader(out).all()) == [raw(i) for i in range(80)])
for name, bad in (("not one", b"hello" * 20), ("nothing in it", b""), ("half a header", data[:60]), ("a block damaged", data[:r.index[0][0] + 30] + b"xxxxxxxx" + data[r.index[0][0] + 38:])):
    f = os.path.join(tmp, "bad.npxrec"); open(f, "wb").write(bad)
    why = ""
    try: list(R.Reader(f).all())
    except (ValueError, zlib.error) as e: why = str(e)
    check("damaged: " + name, bool(why), why)
os.remove(f)

# live: an even clock
t = time.perf_counter(); rec, w, d = record([page_frame(i) for i in range(60)], "timed", gap=0.0125); took = time.perf_counter() - t
check("live at twice the frames: one in two kept, by the clock", abs(d["frames"] - took * 40) <= 4, (d["frames"], took * 40))
rec, w = R.Recorder(lambda *a: None), Win(); rec.message(w, {"op": "start", "dir": tmp, "mode": "timed", "header": HEADER})
rec.feed(w, page_frame(1)); time.sleep(0.5); rec.feed(w, page_frame(2)); rec.message(w, {"op": "stop"}); wait(w.end)
got = [f[1] for f in R.Reader(fn).all()]
check("live with half a second missing: the frame before stands for it", 18 <= len(got) <= 24 and got[0] == 1 and got[-1] == 2 and got.count(1) >= len(got) - 2, got)
rec, w, d = record([page_frame(i) for i in range(4)], "timed", 100, gap=0.02)
check("a video stopped by hand: what there was until then", d["op"] == "done" and d["frames"] <= 5, d)
rec, w = R.Recorder(lambda *a: None), Win()
rec.message(w, {"op": "start", "dir": tmp, "mode": "timed", "frames": 100, "header": HEADER})
for i in range(4): rec.feed(w, page_frame(i)); time.sleep(0.02)
rec.message(w, {"op": "stop", "whole": True}); wait(w.end); d = w.end()
check("a video's: exactly as long as it is", d["frames"] == 100 and d["seconds"] == 2.5, d)
rec, w, d = record([page_frame(1), page_frame(1, 1, UNIS[:2]), page_frame(1)], "timed", gap=0.025)
check("the patch changed: kept up to there, and said", d["op"] == "done" and d["frames"] <= 2 and "patch changed" in d["note"], d)
R.LIVE_MAX = 0.5; rec, w, d = record([page_frame(1)] * 40, "timed", stop=False, gap=0.025); R.LIVE_MAX = 3600
check("the limit ends it by itself", d and d["op"] == "done" and d["frames"] == 20 and "hour" in d["note"], d)
rec, w = R.Recorder(lambda *a: None), Win(); rec.message(w, {"op": "start", "dir": tmp, "mode": "each", "header": dict(HEADER, name="Gone")}); w2 = Win(); rec.message(w2, {"op": "start", "dir": tmp, "header": HEADER})
check("one at a time", w2.end() and "another recording" in w2.end()["msg"], w2.got)
rec.feed(w, page_frame(1, 2)); rec.closed(w); wait(w.end)
check("a window gone while it renders: nothing half made left", w.end()["op"] == "cancelled" and not any("Gone" in n for n in os.listdir(tmp)), (w.got, os.listdir(tmp)))
keep, R.KEEP_FREE = R.KEEP_FREE, 1 << 60; rec, w, d = record([]); R.KEEP_FREE = keep
check("a full disk: refused", "2 GB" in d["msg"], d)
rec, w, d = record([], header=dict(HEADER, fps=400)); check("a frame rate that can't be: refused", d["op"] == "error", d)

# .fseq, read by its layout alone
def read_fseq(b):
    data_at, minor, major, head, chans, frames, step, flags, comp, nb, sparse, _ = struct.unpack("<HBBHIIBBBBBB", b[4:24])
    n = nb | (comp & 0xF0) << 4; blocks = [struct.unpack_from("<II", b, 32 + 8 * i) for i in range(n)]
    assert b[:4] == b"PSEQ" and (major, minor) == (2, 0) and head == 32 + 8 * n and sparse == 0
    at, body = data_at, b""
    for _, size in blocks: body += zlib.decompress(b[at:at + size]); at += size
    if not n: body = b[data_at:]
    assert len(body) == chans * frames and (not n or at == len(b))
    return {"chans": chans, "frames": frames, "step": step, "comp": comp & 15, "blocks": blocks, "frame": lambda i: body[i * chans:(i + 1) * chans], "vars": b[head:data_at]}
record([page_frame(i, 2) for i in range(95)]); r = R.Reader(fn); fs = fn[:-7] + ".fseq"
want = lambda i: (lambda x: x[:1024] + x[1024:] + bytes(482))(raw(i))
for comp in (False, True):
    a = R.write_fseq(r, fs, None, comp); q = read_fseq(open(fs, "rb").read())
    check(".fseq %s: 512 channels a universe from channel 1, 25 ms, every frame the same" % ("compressed" if comp else "plain"), (q["chans"], q["frames"], q["step"], q["comp"]) == (1536, 95, 25, 2 if comp else 0) and all(q["frame"](i) == want(i) for i in range(95)) and a["note"] == "", (a, q["blocks"]))
check("its blocks: ten frames first, each starting where the one before ends", [b[0] for b in q["blocks"]][:2] == [0, 10] and [b[0] for b in q["blocks"]] == sorted(b[0] for b in q["blocks"]))
check("the table next to it", open(os.path.join(tmp, "Show- one-two channels.csv"), encoding="utf-8").read().splitlines() == ["controller,address,protocol,universe,fpp start channel,channels", "Left,127.0.0.1,Art-Net,0,1,512", "Left,127.0.0.1,sACN,2,513,512", "Roof,127.0.0.2,DDP,0,1025,512"])
a = R.write_fseq(r, fs, {"Roof"}); q = read_fseq(open(fs, "rb").read())
check("one controller chosen: from channel 1", q["chans"] == 512 and q["frame"](7) == raw(7)[1024:] + bytes(482))
check("none chosen: refused", "Choose" in refused(lambda: R.write_fseq(r, fs, set())))
long = R.Writer(os.path.join(tmp, "long.npxrec"), {"fps": 30, "name": "long", "universes": [dict(r.universes[0])]}, 512)
for i in range(40000): long.add(bytes([i & 255, i >> 8]) + bytes(510))
long.close(); a = R.write_fseq(R.Reader(long.fn), fs, None, True); q = read_fseq(open(fs, "rb").read())
check("a long one: within 255 blocks, and 30 fps said to play slightly off", len(q["blocks"]) <= 255 and q["frame"](39999)[:2] == bytes([39999 & 255, 39999 >> 8]) and q["step"] == 33 and "%" in a["note"], (len(q["blocks"]), a["note"]))

# .scn for a PixLite: the layout of a file SHOWTime Studio made (4 outputs of 1020 pixels, 300 frames at 30 a second;
# NOUPIX_SCN names that file, to make it again byte for byte from its pixels)
outs = [{"name": "Left", "outputs": 4, "bad": "", "px": [[1, 4, -1], [], [512 + k * 3 for k in range(171)], []]}]
d = R.write_scn(r, fn[:-7] + ".scn", outs, 0); b = open(fn[:-7] + ".scn", "rb").read(); n = 512 + 3 * 512
check(".scn: the header, each output on blocks of its own, none on the empty ones", b[:18] == struct.pack("<I4sIIH", 3 << 8, b"Scen", 2375, 95, 4) and b[18:42] == struct.pack("<12H", 0, 0, 3, 255, 0, 0, 1, 0, 171, 255, 0, 0) and b[42:210] == struct.pack("<3H", 255, 0, 0) * 28 and b[210:212] == b"\2\0" and len(b) == 1024 + 95 * n and b[-512:] == struct.pack("<4sII", b"Scen", 2375, 95).ljust(512, b"\0"), d)
at = 512 + 40 * n
check("each frame: its millisecond, its pixels, dark where there is none", b[at:at + 20] == struct.pack("<4sIII4s", b"Fram", 1000, 0, 1536, b"Pixs") and b[at + 512:at + 522] == bytes([40] * 6 + [0] * 4) and b[at + 1024:at + 1024 + 513] == raw(40)[512:1025] and not any(b[at + 1024 + 513:at + n]))
for what, o, word in (("too many pixels", [dict(outs[0], px=[[0] * 1021])], "1020"), ("not RGB", [dict(outs[0], bad="Not RGB")], "Not RGB"), ("no outputs known", [], "which output"), ("nothing on it", [dict(outs[0], px=[[], []])], "No fixture"), ("past the frame", [dict(outs[0], px=[[1053]])], "fit")):
    check(".scn refused: " + what, word in refused(lambda: R.write_scn(r, fs, o, 0)))
real = os.environ.get("NOUPIX_SCN")
if real:
    a = open(real, "rb").read(); n = 512 + 24 * 512
    made = b"".join(R.scn_bytes((300, (a[512 + i * n + 512:512 + (i + 1) * n] for i in range(300))), 4, [(0, 1020), (6, 1020), (12, 1020), (18, 1020)], 30))
    check("SHOWTime Studio's own file, made again byte for byte", made == a, (len(made), len(a)))

# fades, names, the folder
a, b = page_frame(0), page_frame(200)
m = R.mix_frames(a, b, 0.5)
check("a fade: half way, never past either, the layout kept", len(m) == len(a) and m[:12] == a[:12] and abs(m[13] - 100) <= 1 and R.mix_frames(b, b, 0.37)[13] in (199, 200) and max(R.mix(bytes([255] * 9), bytes([255] * 9), 0.5)) <= 255)
check("other universes: cut", R.mix_frames(page_frame(0, 1, UNIS[:1]), b, 0.5) == b)
check("names no system would take", [R.file_name(x) for x in ("CON", "a:b?", "  .. ", "", "Café ★")] == ["_CON", "a-b-", "Recording", "Recording", "Café ★"], [R.file_name(x) for x in ("CON", "a:b?", "  .. ", "", "Café ★")])
check("only a recording in the folder is reached", all(refused(lambda n=n: R.one(tmp, n)) for n in ("../x.npxrec", "/etc/passwd", "Show- one-two.fseq", "", None)) and refused(lambda: R.folder_of("here")) and R.one(tmp, "Show- one-two.npxrec"))
s = R.Shelf(tmp, lambda *a: None); s.look()
check("found by the file's name or the one inside, in any letters", s.get("show: ONE/two ") and s.get("Show- one-two") and s.get("cut") and not s.get("other"), s.names())

# played: the frames, in a loop, evenly
class Art: last_frame = 0; frames = 0
art = Art(); sent = []; art.send_frame = lambda p, pr: sent.append((time.perf_counter(), p, pr))
pl = R.Playback(art); pl.play(r); time.sleep(3.2); n = len(sent)
seen = [p[13] for _, p, _ in sent]
check("played at its rate, from its start, and round again", abs(n - 128) <= 8 and seen[:3] == [0, 1, 2] and 0 in seen[90:100] and sent[0][1][:12] == page_frame(0)[:12], (n, seen[88:100]))
gaps = [b[0] - a[0] for a, b in zip(sent, sent[1:])]
check("evenly, over the loop's end too", max(gaps) < 0.1, max(gaps))
check("the universes as the window sends them: protocols, addresses, DDP's length", R.universes_of(sent[5][1]) == [(bytes(ip), u, w) for ip, u, w in UNIS], R.universes_of(sent[5][1]))
check("the window's frames are held back meanwhile", pl.live(page_frame(9)) is None)
pl.play(None); time.sleep(0.1); n = len(sent); x = pl.live(page_frame(200)); time.sleep(0.2)
check("back to the window: nothing more from it, faded over a second", len(sent) == n and x[13] < 200 and (time.sleep(1), pl.live(page_frame(200)))[1][13] == 200, (len(sent) - n, x[13]))
print("FAILED:", fails if fails else "none", flush=True); os._exit(1 if fails else 0)
