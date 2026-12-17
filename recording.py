"""nouPix: recordings (.npxrec). The output, every universe, frame by frame, written while it plays or rendered offline
(js/record.js), played back by the bridge with nothing to draw (Player mode), and exported as Falcon Player's .fseq or a PixLite's .scn.
Python standard library only. docs/recording.md describes it for users.

A .npxrec file, every number little endian:
  40 bytes   FIXED: magic "NPXREC" 0 1, the header's length, a frame's length, frames in a block, frames in all, where
             the index is, 8 bytes kept for later. Frames and index are 0 until the recording is finished.
  header     JSON: name, fps, loop, the show's name, universes [{ip, universe, protocol, channels, offset, rgbw,
             controller}] (universe as nouPix counts it, from 0; offset: its first channel in a frame), fixtures, the
             pixel map [{id, name, type, order, bits, gamma, points [x, y, ...], ch [a frame's channel where each pixel
             starts, -1 unpatched]}], outputs, the same by controller and output (write_scn), patch (a fingerprint of both), priority, multicast and sync as they were sent.
  blocks     [frames, length] and that many frames, zlib. A frame is every universe's channels, one after another.
  index      [where, first frame, frames] for each block.
A recording cut short has no index: its blocks are found one after another (Reader), so only its last second is lost.
"""

import json
import os
import queue
import re
import shutil
import subprocess
import struct
import sys
import threading
import time
import urllib.parse
import zlib

EXT = ".npxrec"
MAGIC = b"NPXREC\x00\x01"
FIXED = struct.Struct("<8sIIIIQQ")
BLOCK = struct.Struct("<II")
ENTRY = struct.Struct("<QII")
FRAME_HEAD = struct.Struct("<4sHH")
KEEP_FREE = 2 << 30        # the disk is never filled closer than this
LIVE_MAX = 3600            # seconds a recording made live goes on at most
FADE = 1.0                 # seconds between two recordings, or a recording and the live picture
PREVIEW_EVERY = 1 / 15     # seconds between pictures for the player's own screen
BLOCKS_MAX = 255           # an .fseq file's


def jgpix_dir(sub):
    """Documents/JGPix/<sub>, where recordings and exports go unless another folder is chosen."""
    return os.path.join(os.path.expanduser("~"), "Documents", "JGPix", sub)


def default_dir():
    """Where recordings go unless the Record window names another folder: Documents/JGPix/Recordings."""
    if os.environ.get("NOUPIX_RECORDINGS_DIR"):
        return os.environ["NOUPIX_RECORDINGS_DIR"]
    return jgpix_dir("Recordings")


def export_dir():
    """Where exports (.fseq, .scn) go unless another folder is chosen: Documents/JGPix/Exports. The tests' recordings
    folder keeps them beside the recordings, so no test writes in the real Documents."""
    if os.environ.get("NOUPIX_EXPORTS_DIR"):
        return os.environ["NOUPIX_EXPORTS_DIR"]
    if os.environ.get("NOUPIX_RECORDINGS_DIR"):
        return os.environ["NOUPIX_RECORDINGS_DIR"]
    return jgpix_dir("Exports")


def folder_of(text, default=None):
    folder = os.path.expanduser(str(text or "").strip()) or (default or default_dir)()
    if not os.path.isabs(folder):
        raise ValueError("Give the folder's whole path.")
    return os.path.normpath(folder)


# The computer's own window for choosing a folder (the Record window's folder buttons). The bridge runs on the computer
# the window is on (the local server only), so the window opens there; it waits until a folder is chosen or it is cancelled.
def choose_folder(start, prompt):
    start = start if start and os.path.isdir(start) else os.path.expanduser("~")
    if sys.platform == "darwin":
        script = ['on run argv', 'activate',
                  'return POSIX path of (choose folder with prompt (item 1 of argv) default location (POSIX file (item 2 of argv)))', 'end run']
        cmd = ["osascript"] + sum([["-e", l] for l in script], []) + [prompt, start]
    elif os.name == "nt":
        ps = ("Add-Type -AssemblyName System.Windows.Forms; $d = New-Object System.Windows.Forms.FolderBrowserDialog; "
              "$d.Description = $env:JG_PROMPT; $d.SelectedPath = $env:JG_START; $d.ShowNewFolderButton = $true; "
              "$f = New-Object System.Windows.Forms.Form -Property @{TopMost = $true}; "
              "if ($d.ShowDialog($f) -eq 'OK') { [Console]::OutputEncoding = [Text.Encoding]::UTF8; Write-Output $d.SelectedPath }")
        cmd = ["powershell", "-NoProfile", "-STA", "-Command", ps]
    elif shutil.which("zenity"):
        cmd = ["zenity", "--file-selection", "--directory", "--title", prompt, "--filename", start.rstrip("/") + "/"]
    else:
        raise ValueError("This computer has no window for choosing a folder. Type the folder's path instead.")
    env = dict(os.environ, JG_PROMPT=prompt, JG_START=start)
    r = subprocess.run(cmd, capture_output=True, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    path = r.stdout.decode("utf-8", "replace").strip()
    return os.path.normpath(path) if r.returncode == 0 and path else None


def file_name(name):
    """A recording's name as a file's, on Windows and macOS alike."""
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", str(name or "")).strip(" .")[:100].strip(" .")
    if re.match(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\.|$)", s):
        s = "_" + s
    return s or "Recording"


def put_in_place(tmp, fn):
    """Replaces fn with tmp. On Windows that fails while another program has fn open, for a moment."""
    for left in range(20, -1, -1):
        try:
            return os.replace(tmp, fn)
        except PermissionError:
            if not left:
                raise
            time.sleep(0.1)


# --------------------------------------------------------------------------- the output's frames

def universes_of(p):
    """The universes of a frame from the page (layoutFrame in output.js): [(address, universe, its length's word)]"""
    if len(p) < 4:
        raise ValueError("not a frame")
    n = struct.unpack_from("<H", p, 2)[0]
    if len(p) != 4 + 520 * n:
        raise ValueError("not a frame")
    return [FRAME_HEAD.unpack_from(p, 4 + 520 * i) for i in range(n)]


def channels_of(word):
    """How many of a universe's 512 channels are sent: all, but for DDP only those in use"""
    return word & 0x1FFF if word & 0x4000 else 512


# --------------------------------------------------------------------------- the file

class Writer:
    def __init__(self, fn, header, frame_size):
        self.fn, self.part, self.size = fn, fn + ".part", frame_size
        self.per_block = max(1, round(header["fps"]))
        self.frames, self.index, self.block = 0, [], []
        os.makedirs(os.path.dirname(fn), exist_ok=True)
        text = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.head = (len(text), frame_size, self.per_block)
        self.f = open(self.part, "wb")
        self.f.write(FIXED.pack(MAGIC, *self.head, 0, 0, 0) + text)

    def add(self, raw):
        if len(raw) != self.size:
            raise ValueError("a frame of another length")
        self.block.append(raw)
        self.frames += 1
        if len(self.block) >= self.per_block:
            self.flush()

    def flush(self):
        if not self.block:
            return
        data = zlib.compress(b"".join(self.block), 6)
        self.index.append((self.f.tell(), self.frames - len(self.block), len(self.block)))
        self.f.write(BLOCK.pack(len(self.block), len(data)) + data)
        self.f.flush()
        self.block = []

    def bytes(self):
        return self.f.tell()

    def close(self):
        self.flush()
        finish(self.f, self.head, self.frames, self.index)
        self.f.close()
        put_in_place(self.part, self.fn)

    def drop(self):
        self.f.close()
        try:
            os.remove(self.part)
        except OSError:
            pass


def finish(f, head, frames, index):
    f.seek(0, 2)
    at = f.tell()
    f.write(struct.pack("<I", len(index)) + b"".join(ENTRY.pack(*e) for e in index))
    f.seek(0)
    f.write(FIXED.pack(MAGIC, *head, frames, at, 0))
    f.flush()
    os.fsync(f.fileno())


class Reader:
    """A recording's header and frames. The file is opened for each block read and closed again: on Windows one kept
    open couldn't be replaced by a new recording."""

    def __init__(self, fn):
        self.fn = fn
        with open(fn, "rb") as f:
            fixed = f.read(FIXED.size)
            if len(fixed) < FIXED.size or fixed[:8] != MAGIC:
                raise ValueError("%s is not a JGPix recording this version can read." % os.path.basename(fn))
            _, n, self.size, per, self.frames, at, _ = FIXED.unpack(fixed)
            self.head = (n, self.size, per)
            size = os.fstat(f.fileno()).st_size
            if n > size or at > size:
                raise ValueError("%s is cut short." % os.path.basename(fn))
            try:
                self.header = json.loads(f.read(n).decode("utf-8"))
                self.universes, self.fps = self.header["universes"], float(self.header["fps"])
                for u in self.universes:
                    u["ip"], u["universe"], u["offset"], u["channels"], u["protocol"]
            except (ValueError, KeyError, TypeError):
                raise ValueError("%s is damaged." % os.path.basename(fn))
            self.whole = bool(at)
            if at:
                f.seek(at)
                count = struct.unpack("<I", f.read(4))[0]
                data = f.read(count * ENTRY.size)
                self.index = [ENTRY.unpack_from(data, i * ENTRY.size) for i in range(len(data) // ENTRY.size)]
            else:
                self.index, self.frames, at = [], 0, FIXED.size + n
                while at + BLOCK.size <= size:
                    f.seek(at)
                    k, length = BLOCK.unpack(f.read(BLOCK.size))
                    if not k or at + BLOCK.size + length > size:
                        break
                    self.index.append((at, self.frames, k))
                    self.frames += k
                    at += BLOCK.size + length
                self.end = at
        if not self.frames or not 1 <= self.fps <= 100 or not self.size or max((u["offset"] + u["channels"] for u in self.universes), default=0) > self.size:
            raise ValueError("%s is empty or damaged." % os.path.basename(fn))
        self.name = str(self.header.get("name") or "")

    def block(self, i):
        """The frames of block i: (the first one's number, their bytes)"""
        at, first, n = self.index[i]
        with open(self.fn, "rb") as f:
            f.seek(at)
            k, length = BLOCK.unpack(f.read(BLOCK.size))
            data = zlib.decompress(f.read(length))
        if k != n or len(data) != n * self.size:
            raise ValueError("%s is damaged." % os.path.basename(self.fn))
        return first, data

    def all(self):
        for i in range(len(self.index)):
            data = self.block(i)[1]
            for at in range(0, len(data), self.size):
                yield data[at:at + self.size]

    def about(self):
        return {"file": os.path.basename(self.fn), "name": self.name, "fps": self.fps, "frames": self.frames, "seconds": self.frames / self.fps,
                "bytes": os.path.getsize(self.fn), "universes": len(self.universes), "whole": self.whole, "patch": self.header.get("patch"),
                "controllers": list(dict.fromkeys(str(u.get("controller") or u["ip"]) for u in self.universes))}


def recover(fn):
    """A recording cut short (name.npxrec.part) made whole, up to its last block"""
    r = Reader(fn)
    out = fn[:-len(".part")]
    if os.path.exists(out):
        out = out[:-len(EXT)] + " (recovered)" + EXT
    with open(fn, "r+b") as f:
        f.truncate(r.end)
        finish(f, r.head, r.frames, r.index)
    put_in_place(fn, out)
    return out


# --------------------------------------------------------------------------- recording

class Recorder:
    """One recording at a time, from the window that asked for it. Its frames come as the output's own (a live
    recording, put on an even clock: one the window was late with is repeated) or marked as only to be recorded (one
    each, in order). They are compressed and written on a thread of their own, so the output never waits for the disk."""

    def __init__(self, log=print):
        self.log, self.lock = log, threading.RLock()
        self.ws = self.job = None

    def message(self, ws, m):
        op = m.get("op")
        if op == "start":
            try:
                self.start(ws, m)
            except (ValueError, OSError, TypeError, KeyError) as e:
                ws.send_json({"t": "rec", "op": "error", "msg": "Could not record: %s" % (getattr(e, "strerror", None) or e)})
        elif ws is self.ws and self.job and op in ("stop", "cancel"):
            self.end(op == "stop", m.get("whole") is True)

    def start(self, ws, m):
        with self.lock:
            if self.job:
                raise ValueError("another recording is running.")
            header = m["header"]
            fps = float(header["fps"])
            if not 1 <= fps <= 100:
                raise ValueError("that frame rate can't be recorded.")
            folder = folder_of(m.get("dir"))
            os.makedirs(folder, exist_ok=True)
            if shutil.disk_usage(folder).free < KEEP_FREE:
                raise ValueError("the disk has less than 2 GB free.")
            timed = m.get("mode") != "each"
            limit = int(m.get("frames") or 0) or (int(LIVE_MAX * fps) if timed else 0)
            self.ws = ws
            self.job = {"fn": os.path.join(folder, file_name(header.get("name")) + EXT), "header": header, "fps": fps, "timed": timed, "limit": limit,
                        "exact": int(m.get("frames") or 0), "n": 0, "t0": None, "last": None, "key": None, "q": queue.Queue(400), "note": "", "keep": True}
            threading.Thread(target=self.write, args=(ws, self.job), daemon=True).start()
        ws.send_json({"t": "rec", "op": "started", "file": os.path.basename(self.job["fn"])})

    def feed(self, ws, p):
        """A frame from a window: the output's (type 1), or one only to be recorded (type 2)"""
        job = self.job
        if not job or ws is not self.ws or not job["timed"] and p[0] != 2:
            return
        with self.lock:
            if self.job is not job:
                return
            try:
                key = universes_of(p)
            except (ValueError, struct.error):
                return
            if job["key"] is None:
                job["key"], job["flags"] = key, p[1]
                job["cut"] = [(4 + 520 * i + 8, channels_of(w)) for i, (_, _, w) in enumerate(key)]
            elif key != job["key"]:
                job["note"] = "The patch changed, so the recording ended there."
                return self.end(True)
            raw = b"".join([p[at:at + n] for at, n in job["cut"]])
            again = 1
            if job["timed"]:
                now = time.perf_counter()
                if job["t0"] is None:
                    job["t0"] = now
                late = (now - job["t0"]) * job["fps"] - job["n"]   # frames this one is after its turn
                if late < -0.6:
                    return
                again = 1 + max(0, round(late)) if late > 1.5 else 1
            for k in range(again):
                if job["limit"] and job["n"] >= job["limit"]:
                    break
                try:   # (repeated: the frame before, as nothing newer had come)
                    job["q"].put(raw if k == again - 1 or job["last"] is None else job["last"], timeout=None if not job["timed"] else 0.5)
                except queue.Full:
                    job["note"] = "The disk was too slow, so the recording ended there."
                    return self.end(True)
                job["n"] += 1
            job["last"] = raw
            if job["limit"] and job["n"] >= job["limit"] and not job["exact"]:
                job["note"] = "It ended after an hour, the longest a live recording goes on."
                self.end(True)

    def end(self, keep, whole=False):
        """Over. whole: what is recorded came to its own end, so the file is as long as was asked, to the frame."""
        with self.lock:
            job, self.job = self.job, None
            if not job:
                return
            job["keep"] = keep
            if keep and whole and job["last"] is not None:
                for _ in range(job["exact"] - job["n"]):
                    job["q"].put(job["last"])
            job["q"].put(None)

    def closed(self, ws):
        """The window is gone: a live recording is kept as far as it came, a rendered one isn't whole"""
        with self.lock:
            if ws is self.ws and self.job:
                self.end(self.job["timed"])

    def write(self, ws, job):
        w, told, size, error = None, time.monotonic(), 0, None
        while True:
            raw = job["q"].get()
            if raw is None:
                break
            if error:
                continue
            try:
                if w is None:
                    if not job["key"] or not raw:
                        raise ValueError("no universes are patched.")
                    w = Writer(job["fn"], self.header(job), len(raw))
                w.add(raw)
                now = time.monotonic()
                if now - told > 0.4:
                    told = now
                    ws.send_json({"t": "rec", "op": "progress", "frames": w.frames, "bytes": w.bytes()})
                    if shutil.disk_usage(os.path.dirname(job["fn"])).free < KEEP_FREE:
                        job["note"] = "The disk had less than 2 GB left, so the recording ended there."
                        threading.Thread(target=self.end, args=(True,), daemon=True).start()
            except (OSError, ValueError, KeyError, TypeError) as e:
                error = "Could not record: %s" % (getattr(e, "strerror", None) or e)
                threading.Thread(target=self.end, args=(False,), daemon=True).start()
        try:
            if w and not error and job["keep"]:
                frames = w.frames
                w.close()
                size = os.path.getsize(job["fn"])
                self.log("Recorded %s: %d frames." % (os.path.basename(job["fn"]), frames))
                return ws.send_json({"t": "rec", "op": "done", "file": os.path.basename(job["fn"]), "dir": os.path.dirname(job["fn"]),
                                     "frames": frames, "seconds": frames / job["fps"], "bytes": size, "note": job["note"]})
            if w:
                w.drop()
            elif job["keep"] and not error:
                error = "Nothing was recorded: no frames came."
        except OSError as e:
            error = "Could not finish the recording: %s" % (e.strerror or e)
        ws.send_json({"t": "rec", "op": "error", "msg": error} if error else {"t": "rec", "op": "cancelled"})

    @staticmethod
    def header(job):
        """The page's header, with the universes as the frames have them"""
        given, at, unis = job["header"], 0, []
        names = given.get("controllers") or []
        for i, (ip, u, w) in enumerate(job["key"]):
            n = channels_of(w)
            unis.append({"ip": ".".join(str(b) for b in ip), "universe": u, "protocol": "ddp" if w & 0x4000 else "sacn" if w & 0x8000 else "artnet",
                         "channels": n, "offset": at, "rgbw": bool(w & 0x4000 and w & 0x2000), "controller": str(names[i]) if i < len(names) else ""})
            at += n
        return {"name": str(given.get("name") or ""), "fps": job["fps"], "loop": True, "show": str(given.get("show") or ""), "made": time.strftime("%Y-%m-%d %H:%M:%S"),
                "universes": unis, "fixtures": given.get("fixtures") or [], "outputs": given.get("outputs") or [], "patch": given.get("patch"), "priority": int(given.get("priority", 100)),
                "multicast": bool(job["flags"] & 4), "sync": bool(job["flags"] & 1)}


# --------------------------------------------------------------------------- .fseq (Falcon Player)

def fpp_channels(universes, controllers=None):
    """Where each universe lands in FPP: 512 channels each, the controllers in the recording's order, each one's
    universes in theirs, from channel 1 (0 here)"""
    order = list(dict.fromkeys((u.get("controller") or u["ip"]) for u in universes))
    picked = [u for u in universes if controllers is None or (u.get("controller") or u["ip"]) in controllers]
    picked.sort(key=lambda u: (order.index(u.get("controller") or u["ip"]), u["ip"], u["universe"]))
    return [(512 * i, u) for i, u in enumerate(picked)]


def fseq_head(channels, frames, step, blocks, compression):
    """FSEQ v2 as FPP's own FSEQFile.cpp has it: 32 bytes, 8 a block (first frame, length), then what made it ('sp')"""
    made = b"nouPix\0"
    made = struct.pack("<H", 4 + len(made)) + b"sp" + made
    fixed = 32 + 8 * len(blocks)
    n = len(blocks)
    return (b"PSEQ" + struct.pack("<HBBHIIBBBBBB", fixed + len(made), 0, 2, fixed, channels, frames, step, 0, compression | (n >> 4) & 0xF0, n & 0xFF, 0, 0)
            + struct.pack("<Q", int(time.time() * 1e6)) + b"".join(struct.pack("<II", f, size) for f, _, size in blocks) + made)


def write_fseq(reader, fn, controllers=None, compress=False):
    """The recording as fn, and a table of its channels next to it (name channels.csv). Returns what to tell."""
    places = fpp_channels(reader.universes, controllers)
    if not places:
        raise ValueError("Choose a controller.")
    step = round(1000 / reader.fps)
    total, frames = 512 * len(places), reader.frames
    parts = [(u["offset"], u["offset"] + u["channels"], b"\0" * (512 - u["channels"])) for _, u in places]
    made = (b"".join([raw[a:b] + pad for a, b, pad in parts]) for raw in reader.all())
    blocks = []
    if compress:   # the first block 10 frames, so playing starts fast, the others about 64 KB
        blocks = [[0, min(10, frames), 0]]
        left = frames - blocks[0][1]
        per = max(2, (64 << 10) // total, -(-left // (BLOCKS_MAX - 1)))
        while left > 0:
            blocks.append([frames - left, min(per, left), 0])
            left -= per
    tmp = fn + ".part"
    try:
        with open(tmp, "wb") as f:
            f.write(fseq_head(total, frames, step, blocks, 2 if compress else 0))
            if compress:
                for b in blocks:
                    z = zlib.compressobj(6)
                    for _ in range(b[1]):
                        b[2] += f.write(z.compress(next(made)))
                    b[2] += f.write(z.flush())
                f.seek(0)
                f.write(fseq_head(total, frames, step, blocks, 2))
            else:
                for frame in made:
                    f.write(frame)
        put_in_place(tmp, fn)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    table = fn[:-5] + " channels.csv"
    with open(table, "w", newline="", encoding="utf-8") as f:
        import csv
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["controller", "address", "protocol", "universe", "fpp start channel", "channels"])
        for at, u in places:
            w.writerow([u.get("controller") or "", u["ip"], {"artnet": "Art-Net", "sacn": "sACN", "ddp": "DDP"}[u["protocol"]], u["universe"] + (u["protocol"] == "sacn"), at + 1, 512])
    drift = abs(step * reader.fps / 1000 - 1)
    return {"file": os.path.basename(fn), "table": os.path.basename(table), "dir": os.path.dirname(fn), "channels": total, "frames": frames, "step": step, "bytes": os.path.getsize(fn),
            "note": "FPP counts whole milliseconds a frame, so it plays %.1f%% %s." % (100 * drift, "slower" if step * reader.fps > 1000 else "faster") if drift > 0.001 else ""}


# --------------------------------------------------------------------------- .scn (Advatek PixLite Mk3, SHOWTime)

SCN_OUTPUTS = 32           # places in the header, one an output
SCN_PIXELS = 1020          # RGB pixels on one output, a PixLite Mk3's most


def scn_bytes(frames, outputs, places, fps):
    """A SHOWTime scene, as SHOWTime Studio writes it (worked out from one of its files, tests/test_recfile.py makes the
    same one again), in blocks of 512 bytes as on the card:
      1 block       "Scen" at 4, milliseconds, frames, how many outputs, then for each of 32 outputs the block its pixels
                    start on, 0 and how many pixels (block 255: no output). At 210 a 2 whose meaning isn't known.
      each frame    a block: "Fram", its millisecond, 0, the pixels' length, "Pixs"; then the pixels, 3 bytes each
      1 block       "Scen", milliseconds, frames again
    frames: how many, and each one's pixels, every output's filled up to whole blocks; outputs: how many the controller has;
    places: [(first block, pixels)], None for an output with nothing on it."""
    blocks = sum(-(-p[1] * 3 // 512) for p in places if p)
    table = b"".join(struct.pack("<HHH", p[0], 0, p[1]) if p else struct.pack("<HHH", 255, 0, 0) for p in places + [None] * (SCN_OUTPUTS - len(places)))
    count, ms = frames[0], lambda i: int(i * 1000 / fps + 0.5)
    about = struct.pack("<4sII", b"Scen", ms(count), count)
    head = struct.pack("<I", blocks << 8) + about + struct.pack("<H", outputs) + table + struct.pack("<H", 2)
    yield head.ljust(512, b"\0")
    for i, pixels in enumerate(frames[1]):
        yield struct.pack("<4sIII4s", b"Fram", ms(i), 0, blocks * 512, b"Pixs").ljust(512, b"\0") + pixels
    yield about.ljust(512, b"\0")


def write_scn(reader, fn, controllers, pick):
    """One controller's outputs as a scene its PixLite plays from its card. controllers: the recording's outputs map
    (recMap in js/record.js): [{name, outputs, bad, px: [[a frame's channel where each pixel starts, -1 none], ...]}]"""
    if not isinstance(controllers, list) or not controllers:
        raise ValueError("This recording doesn't say which output each pixel is on. Open the project it was made with and try again, or record it again.")
    if not isinstance(pick, int) or not 0 <= pick < len(controllers):
        raise ValueError("Choose a controller.")
    c = controllers[pick]
    if c.get("bad"):
        raise ValueError(str(c["bad"]))
    outs = [[int(at) for at in px] for px in c["px"]]
    count = max(1, min(SCN_OUTPUTS, int(c["outputs"])))
    if len(outs) > SCN_OUTPUTS:
        raise ValueError("A PixLite has at most %d outputs." % SCN_OUTPUTS)
    if not any(outs):
        raise ValueError("No fixture is on this controller.")
    for i, px in enumerate(outs):
        if len(px) > SCN_PIXELS:
            raise ValueError("Output %d has %d pixels. A PixLite's takes %d." % (i + 1, len(px), SCN_PIXELS))
        if any(at + 3 > reader.size for at in px):
            raise ValueError("The outputs don't fit this recording.")
    places, block = [], 0
    for px in outs:
        places.append((block, len(px)) if px else None)
        block += -(-len(px) * 3 // 512)
    if block > 255:
        raise ValueError("That is more than a scene file holds.")

    def frames():
        for raw in reader.all():
            yield b"".join([b"".join([raw[at:at + 3] if at >= 0 else b"\0\0\0" for at in px]).ljust(-(-len(px) * 3 // 512) * 512, b"\0") for px in outs if px])
    tmp, size = fn + ".part", 0
    try:
        with open(tmp, "wb") as f:
            for part in scn_bytes((reader.frames, frames()), count, places, reader.fps):
                size += f.write(part)
        put_in_place(tmp, fn)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return {"file": os.path.basename(fn), "dir": os.path.dirname(fn), "frames": reader.frames, "outputs": [len(px) for px in outs], "bytes": size}


# --------------------------------------------------------------------------- playing

def mix(a, b, t):
    """Bytes from a to b, t of the way: each table's share rounds down, so adding them as two long numbers never carries"""
    k = max(0, min(256, round(256 * t)))
    x = a.translate(bytes([v * (256 - k) >> 8 for v in range(256)]))
    y = b.translate(bytes([v * k >> 8 for v in range(256)]))
    return (int.from_bytes(x, "little") + int.from_bytes(y, "little")).to_bytes(len(a), "little")


def mix_frames(a, b, t):
    """Two frames as the page lays them out, mixed; with other universes in them there is nothing to mix: b"""
    if t >= 1 or not a or len(a) != len(b):
        return b
    try:
        if universes_of(a) != universes_of(b):
            return b
    except (ValueError, struct.error):
        return b
    out, at = bytearray(b), range(12, len(b), 520)
    mixed = mix(b"".join([a[i:i + 512] for i in at]), b"".join([b[i:i + 512] for i in at]), t)
    for k, i in enumerate(at):
        out[i:i + 512] = mixed[512 * k:512 * k + 512]
    return bytes(out)


class Playback:
    """Plays a recording in a loop through the bridge's own sending, on its own clock: no window is needed. While one
    plays, the window's frames are not sent (ArtNet.frame_from asks live())."""

    def __init__(self, art, preview=lambda raw: None, log=print):
        self.art, self.preview, self.log = art, preview, log
        self.lock = threading.Lock()
        self.rec, self.dark, self.before, self.since, self.last = None, False, None, -1e9, None
        self.error, self.turn = None, 0
        self.wake = threading.Event()
        self.shown, self.show = None, threading.Event()
        if os.name == "nt":   # Windows' timers are 15 ms apart unless asked for better
            try:
                import ctypes
                ctypes.windll.winmm.timeBeginPeriod(1)
            except (OSError, AttributeError):
                pass
        threading.Thread(target=self.run, daemon=True).start()
        threading.Thread(target=self.previews, daemon=True).start()

    def play(self, reader, dark=False):
        """A recording from its start, faded into from what went out last; None: back to the window's frames. dark: its
        universes with every channel 0, for a night that is off."""
        with self.lock:
            self.before, self.since = self.last, time.perf_counter()
            self.rec, self.dark, self.error = reader, dark, None
            self.turn += 1
        self.wake.set()

    def faded(self, frame):
        t = (time.perf_counter() - self.since) / FADE
        if t < 1:
            frame = mix_frames(self.before, frame, t)
        return frame

    def live(self, frame):
        """A window's frame: as it should go out, or None while a recording plays"""
        with self.lock:
            if self.rec:
                return None
            self.last = self.faded(frame)
            return self.last

    @staticmethod
    def blank(r):
        """A frame of r's universes with every channel 0, and where each one's channels go in it"""
        h = r.header
        f = bytearray(struct.pack("<BBH", 1, 8 | (1 if h.get("sync") else 0) | (4 if h.get("multicast") else 0), len(r.universes)))
        places = []
        for u in r.universes:
            n = int(u["channels"])
            word = n | 0x4000 | (0x2000 if u.get("rgbw") else 0) if u["protocol"] == "ddp" else 512 | (0x8000 if u["protocol"] == "sacn" else 0)
            f += FRAME_HEAD.pack(bytes(int(x) for x in u["ip"].split(".")), u["universe"], word)
            places.append((len(f), int(u["offset"]), n))
            f += bytes(512)
        return f, places

    def run(self):
        while True:
            self.wake.wait()
            self.wake.clear()
            with self.lock:
                r, dark, turn = self.rec, self.dark, self.turn
            if not r:
                continue
            try:
                self.loop(r, dark, turn)
            except Exception as e:   # a file damaged or gone: the player plays the preset live instead
                self.log("Player: the recording %s stopped: %s" % (os.path.basename(r.fn), e))
                with self.lock:
                    if self.turn == turn:
                        self.rec, self.error = None, r.fn

    def loop(self, r, dark, turn):
        frame, places = self.blank(r)
        priority = max(0, min(200, int(r.header.get("priority", 100))))
        n_blocks = len(r.index)
        ahead = {}   # the next block is read on a thread of its own, so the lights never wait for the disk

        def fetch(i, box):
            try:
                box["data"] = r.block(i)
            except Exception as e:
                box["error"] = e

        def ask(i):
            box = {}
            box["thread"] = threading.Thread(target=fetch, args=(i, box), daemon=True)
            box["thread"].start()
            ahead.clear()
            ahead[i] = box
        i, (first, data) = 0, (0, bytes(r.size)) if dark else r.block(0)
        frames = 1 if dark else r.frames
        if not dark:
            ask(1 % n_blocks)
        start, n, shown = time.perf_counter(), 0, 0.0
        while True:
            at = n % frames
            while not first <= at < first + len(data) // r.size:
                i = (i + 1) % n_blocks
                if i not in ahead:
                    ask(i)
                box = ahead[i]
                box["thread"].join()
                if "error" in box:
                    raise box["error"]
                first, data = box["data"]
                ask((i + 1) % n_blocks)
            raw = data[(at - first) * r.size:(at - first + 1) * r.size]
            for to, off, k in places:
                frame[to:to + k] = raw[off:off + k]
            with self.lock:
                if self.turn != turn:
                    return
                self.last = out = self.faded(bytes(frame))
            self.art.send_frame(out, priority)
            self.art.frames += 1
            self.art.last_frame = time.time()
            now = time.perf_counter()
            if now - shown >= PREVIEW_EVERY:
                shown, self.shown = now, raw
                self.show.set()
            # the next frame's turn; after a stall (the computer slept) the ones missed are left out
            n = max(n + 1, int((now - start) * r.fps))
            wait = start + n / r.fps - time.perf_counter()
            if wait > 0:
                time.sleep(wait)

    def previews(self):
        while True:
            self.show.wait()
            self.show.clear()
            try:
                self.preview(self.shown)
            except Exception:
                pass


class Shelf:
    """The recordings in a folder by name, looked at again every 2 seconds. A name is the file's, or the one inside."""

    def __init__(self, folder, log=print):
        self.folder, self.log = folder, log
        self.files, self.looked, self.bad = {}, -1e9, {}

    def look(self):
        """True when a recording came, went or changed"""
        if time.monotonic() - self.looked < 2:
            return False
        self.looked, found, changed = time.monotonic(), {}, False
        try:
            entries = [(e.path, e.stat()) for e in os.scandir(self.folder) if e.name.lower().endswith(EXT) and not e.name.startswith(".")]
        except OSError:
            entries = []
        for fn, st in sorted(entries, key=lambda x: x[0]):
            stamp = (st.st_mtime_ns, st.st_size)
            was = self.files.get(fn)
            if was and was[0] == stamp:
                found[fn] = was
                continue
            if self.bad.get(fn, (None,))[0] == stamp:
                continue
            changed = True
            try:
                found[fn] = (stamp, Reader(fn))
                self.bad.pop(fn, None)
            except (OSError, ValueError, struct.error) as e:
                self.bad[fn] = (stamp, str(e))
                self.log("Player: %s" % e)
        here = {fn for fn, _ in entries}
        self.bad = {fn: v for fn, v in self.bad.items() if fn in here}
        changed = changed or set(found) != set(self.files)
        self.files = found
        return changed

    def get(self, name):
        want = str(name or "").strip().lower()
        for by in (lambda r: os.path.basename(r.fn)[:-len(EXT)], lambda r: r.name):
            for _, r in self.files.values():
                if by(r).strip().lower() in (want, file_name(want).lower()):
                    return r
        return None

    def names(self):
        return [r.name.strip() or os.path.basename(r.fn)[:-len(EXT)] for _, r in self.files.values()]

    def errors(self):
        return [e for _, e in self.bad.values()]


# --------------------------------------------------------------------------- the editor's part of the local server

def listed(folder, busy=None):
    out = []
    try:
        names = sorted(os.listdir(folder), key=str.lower)
    except OSError:
        names = []
    for n in names:
        fn = os.path.join(folder, n)
        if n.startswith(".") or not n.lower().endswith((EXT, EXT + ".part")) or fn == busy:
            continue
        try:
            out.append(Reader(fn).about())
        except (OSError, ValueError, struct.error) as e:
            out.append({"file": n, "error": str(e)})
    return out


def one(folder, name):
    """A recording in the folder by its file name, and nothing else on the disk"""
    name = str(name or "")
    if os.path.basename(name) != name or not name.lower().endswith((EXT, EXT + ".part")) or not os.path.isfile(os.path.join(folder, name)):
        raise ValueError("That recording isn't there.")
    return os.path.join(folder, name)


_opened = {}   # the recording looked at last: its header isn't read again for every second of it


def opened(fn):
    st = os.stat(fn)
    key = (fn, st.st_mtime_ns, st.st_size)
    r = _opened.get(key)
    if r is None:
        r = Reader(fn)
        _opened.clear()
        _opened[key] = r
    return r


def web_get(handler, recorder, url):
    if url.path not in ("/recordings", "/recordings/get", "/recordings/about", "/recordings/universe"):
        return False
    q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
    try:
        folder = folder_of(q.get("dir"))
        if url.path == "/recordings":
            if not q.get("dir"):
                os.makedirs(folder, exist_ok=True)
            job = recorder.job
            handler.reply_json(200, {"dir": folder, "out": folder_of(q.get("out"), export_dir), "files": listed(folder, job["fn"] + ".part" if job else None)})
            return True
        fn = one(folder, q.get("file"))
        if url.path == "/recordings/about":   # for the Record window's preview
            r = opened(fn)
            handler.reply_json(200, dict(r.about(), outputs=r.header.get("outputs") or [], map=r.header.get("fixtures") or [], unis=r.universes, block=r.index[0][2]))
            return True
        if url.path == "/recordings/universe":   # one block (a second) of one universe's channels
            r, u, i = opened(fn), int(q.get("u", -1)), int(q.get("block", -1))
            if not (0 <= u < len(r.universes) and 0 <= i < len(r.index)):
                raise ValueError("There is no such part.")
            at, n, data = r.universes[u]["offset"], r.universes[u]["channels"], r.block(i)[1]
            body = b"".join([data[k + at:k + at + n] for k in range(0, len(data), r.size)])
            handler.send_response(200)
            handler.send_header("Content-Type", "application/octet-stream")
            handler.send_header("Content-Length", str(len(body)))
            handler.end_headers()
            handler.wfile.write(body)
            return True
        f = open(fn, "rb")
    except ConnectionError:
        handler.close_connection = True
        return True
    except (OSError, ValueError, struct.error, zlib.error) as e:
        handler.reply_json(400, {"error": str(e)})
        return True
    with f:
        handler.send_response(200)
        handler.send_header("Content-Type", "application/octet-stream")
        handler.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(os.path.basename(fn)))
        handler.send_header("Content-Length", str(os.fstat(f.fileno()).st_size))
        handler.end_headers()
        try:
            shutil.copyfileobj(f, handler.wfile, 1 << 20)
        except (ConnectionError, OSError):
            handler.close_connection = True
    return True


def out_base(m, fn):
    """An export's path without its extension: the recording's name in the exports folder (made if it isn't there)."""
    out = folder_of(m.get("out"), export_dir)
    os.makedirs(out, exist_ok=True)
    name = os.path.basename(fn)
    return os.path.join(out, name[:name.lower().rindex(EXT)])


def web_post(handler, recorder, path, length):
    if path not in ("/recordings/fseq", "/recordings/scn", "/recordings/delete", "/recordings/recover", "/recordings/choose"):
        return False
    try:
        m = json.loads(handler.rfile.read(min(length, 1 << 24)).decode("utf-8"))
        if path == "/recordings/choose":
            kind = "out" if m.get("what") == "out" else "dir"
            start = folder_of(m.get("start"), export_dir if kind == "out" else default_dir)
            os.makedirs(start, exist_ok=True)
            got = choose_folder(start, "Choose where exports go" if kind == "out" else "Choose where recordings go")
            handler.reply_json(200, {"ok": True, "dir": got} if got else {"ok": False, "cancel": True})
            return True
        fn = one(folder_of(m.get("dir")), m.get("file"))
        job = recorder.job
        if job and fn in (job["fn"], job["fn"] + ".part"):
            raise ValueError("It is being recorded.")
        if path == "/recordings/delete":
            os.remove(fn)
            r = {"ok": True}
        elif path == "/recordings/recover":
            if not fn.endswith(".part"):
                raise ValueError("That recording is whole.")
            r = {"ok": True, "file": os.path.basename(recover(fn))}
        elif path == "/recordings/scn":
            rec, base = Reader(fn), out_base(m, fn)
            outs = rec.header.get("outputs") or m.get("outputs")   # (one from before outputs were kept: the page's, whose patch is the same)
            i = m.get("controller")
            name = " - " + file_name(outs[i]["name"]) if isinstance(outs, list) and len(outs) > 1 and isinstance(i, int) and 0 <= i < len(outs) else ""
            r = write_scn(rec, base + name + ".scn", outs, i)
            r["ok"] = True
        else:
            picked = m.get("controllers")
            r = write_fseq(Reader(fn), out_base(m, fn) + ".fseq", set(map(str, picked)) if isinstance(picked, list) else None, m.get("compress") is True)
            r["ok"] = True
        handler.reply_json(200, r)
    except (OSError, ValueError, KeyError, AttributeError, TypeError, struct.error, zlib.error) as e:
        handler.reply_json(400, {"ok": False, "error": getattr(e, "strerror", None) or str(e)})
    return True


if __name__ == "__main__":   # what is in a recording:  python3 recording.py file.npxrec
    for arg in sys.argv[1:]:
        rec = Reader(arg)
        print(json.dumps(rec.about(), indent=2, ensure_ascii=False))
        for uni in rec.universes:
            print("  %(controller)s  %(ip)s  %(protocol)s  universe %(universe)d  %(channels)d channels from %(offset)d" % uni)
