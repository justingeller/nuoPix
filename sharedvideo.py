"""Video from another program on this computer: Syphon (Mac) and Spout (Windows).

Both share pictures between programs on the graphics card, which a web page can't reach. The bridge runs this file's
part in a helper process of its own (noupix.py --share-helper), so a graphics driver that fails never takes the bridge
and the lights with it: the helper lists the programs sending, takes each new picture, makes it small on the graphics
card where it can (a fixture needs few pixels), reads it back and passes it on as RGBA. From there it goes the way NDI
and OMT do (VideoIn in noupix.py).

Nothing here is compiled: the libraries are called with ctypes. Syphon's comes with nouPix (native/README.md); Spout's
is put in ~/.noupix/spout, as OMT's is."""

import ctypes as C
import json
import os
import struct
import sys
import threading
import time

PROTO = "syphon" if sys.platform == "darwin" else "spout" if os.name == "nt" else None
LABEL = {"syphon": "Syphon", "spout": "Spout"}
# How wide a picture is at most, by its quality (Light, 720p, 1080p), and how many a second
WIDTHS = (640, 1280, 1920)
RATES = (60, 60, 30)
REPEAT = 1.0   # seconds after which a still picture is sent again, to say its program is still there


def native(*names):
    """A file of native/, next to this one (in the desktop app, where PyInstaller puts it)."""
    return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "native", *names)


def small(w, h, quality):
    """The size a picture is made: as wide as its quality at most, its shape kept."""
    tw = min(w, WIDTHS[quality])
    return tw, max(1, min(h, round(h * tw / w)))


# --------------------------------------------------------------------------- Syphon

class ObjC:
    """Enough of the Objective-C runtime to call Syphon and Metal."""

    def __init__(self):
        self.rt = C.CDLL("/usr/lib/libobjc.A.dylib")
        self.rt.objc_getClass.restype = self.rt.sel_registerName.restype = C.c_void_p
        self.rt.objc_getClass.argtypes = self.rt.sel_registerName.argtypes = [C.c_char_p]
        self.rt.objc_autoreleasePoolPush.restype = C.c_void_p
        self.rt.objc_autoreleasePoolPop.argtypes = [C.c_void_p]
        self.address = C.cast(self.rt.objc_msgSend, C.c_void_p).value
        self.sels, self.calls = {}, {}

    def cls(self, name):
        return self.rt.objc_getClass(name.encode())

    def __call__(self, obj, sel, *args, res=C.c_void_p, types=()):
        """[obj sel...]: its arguments are objects (or None) unless types says otherwise."""
        key = (res, types or (C.c_void_p,) * len(args))
        f = self.calls.get(key)
        if f is None:   # (objc_msgSend has to be called with the method's own types)
            f = self.calls[key] = C.CFUNCTYPE(res, C.c_void_p, C.c_void_p, *key[1])(self.address)
        s = self.sels.get(sel)
        if s is None:
            s = self.sels[sel] = self.rt.sel_registerName(sel.encode())
        return f(obj, s, *args)

    def string(self, s):
        return self(self.cls("NSString"), "stringWithUTF8String:", s.encode("utf-8"), types=(C.c_char_p,))

    def text(self, s):
        return (self(s, "UTF8String", res=C.c_char_p) or b"").decode("utf-8", "replace") if s else ""

    def pool(self):
        return Pool(self.rt)


class Pool:
    """with objc.pool(): what is made meanwhile and not kept is let go at the end."""

    def __init__(self, rt):
        self.rt = rt

    def __enter__(self):
        self.p = self.rt.objc_autoreleasePoolPush()

    def __exit__(self, *e):
        self.rt.objc_autoreleasePoolPop(self.p)


class Size3(C.Structure):   # MTLSize and MTLOrigin
    _fields_ = [("x", C.c_size_t), ("y", C.c_size_t), ("z", C.c_size_t)]


# The picture made small: each point the mean of those it covers (up to 6 by 6), so a thin line doesn't flicker as it
# moves. Syphon keeps pictures bottom row first, and colours multiplied by their alpha: turned over, and shown on black.
SHADER = """
#include <metal_stdlib>
using namespace metal;
struct V { float4 at [[position]]; float2 uv; };
vertex V vmain(uint i [[vertex_id]]) {
  float2 p = float2((i << 1) & 2, i & 2);
  return { float4(p * 2 - 1, 0, 1), p };
}
fragment float4 fmain(V in [[stage_in]], texture2d<float> pic [[texture(0)]]) {
  constexpr sampler s(filter::linear, address::clamp_to_edge);
  float2 step = float2(dfdx(in.uv.x), abs(dfdy(in.uv.y)));
  int2 n = clamp(int2(ceil(step * float2(pic.get_width(), pic.get_height()) - 0.01)), 1, 6);
  float3 c = 0;
  for (int y = 0; y < n.y; y++) for (int x = 0; x < n.x; x++)
    c += pic.sample(s, in.uv + step * ((float2(x, y) + 0.5) / float2(n) - 0.5), level(0)).rgb;
  return float4(c / float(n.x * n.y), 1);
}
"""


class Syphon:
    """Programs sending with Syphon, and their pictures."""

    def __init__(self):
        self.lib, self.note = None, ""
        try:
            self.o = o = ObjC()
            self.metal = C.CDLL("/System/Library/Frameworks/Metal.framework/Metal")
            self.cf = C.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
            lib = C.CDLL(native("syphon", "Syphon.dylib"))
        except OSError as e:
            self.note = "Syphon couldn't be loaded: %s" % str(e)[:200]
            return
        self.metal.MTLCreateSystemDefaultDevice.restype = C.c_void_p
        with o.pool():
            self.device = self.metal.MTLCreateSystemDefaultDevice()
            if not self.device:
                self.note = "Syphon needs a graphics card with Metal, and this Mac has none."
                return
            err = C.c_void_p()
            code = o(self.device, "newLibraryWithSource:options:error:", o.string(SHADER), None, C.byref(err),
                     types=(C.c_void_p, C.c_void_p, C.c_void_p))
            d = o(o(o.cls("MTLRenderPipelineDescriptor"), "new"), "autorelease")
            if code:
                o(d, "setVertexFunction:", o(code, "newFunctionWithName:", o.string("vmain")), res=None)
                o(d, "setFragmentFunction:", o(code, "newFunctionWithName:", o.string("fmain")), res=None)
                o(o(o(d, "colorAttachments"), "objectAtIndexedSubscript:", 0, types=(C.c_size_t,)), "setPixelFormat:", 70, res=None, types=(C.c_size_t,))   # RGBA8
                self.pipe = o(self.device, "newRenderPipelineStateWithDescriptor:error:", d, C.byref(err), types=(C.c_void_p, C.c_void_p))
            if not code or not self.pipe:
                self.note = "Syphon's pictures can't be read on this Mac: %s" % o.text(o(err, "localizedDescription"))[:200]
                return
            self.directory = o(o.cls("SyphonServerDirectory"), "sharedDirectory")
        self.lib = lib

    def run(self, alive):
        """The main thread: macOS tells of programs that start and stop sending through its run loop."""
        mode = C.c_void_p.in_dll(self.cf, "kCFRunLoopDefaultMode")
        f = self.cf.CFRunLoopRunInMode
        f.argtypes = [C.c_void_p, C.c_double, C.c_ubyte]
        while alive():
            with self.o.pool():
                if f(mode, 0.25, 0) == 1:   # nothing to wait for
                    time.sleep(0.05)

    def listed(self):
        """[(name as shown, its description)]: "Program: name", or just the program's when its picture has no name."""
        o, out, seen = self.o, [], {}
        all_ = o(self.directory, "servers")
        for i in range(o(all_, "count", res=C.c_size_t)):
            d = o(all_, "objectAtIndex:", i, types=(C.c_size_t,))
            app, name = (o.text(o(d, "objectForKey:", o.string("SyphonServerDescription%sKey" % k))) for k in ("AppName", "Name"))
            s = (": ".join(x for x in (app, name) if x) or "Syphon")[:110]
            seen[s] = seen.get(s, 0) + 1
            out.append((s if seen[s] == 1 else "%s (%d)" % (s, seen[s]), d))
        return out

    def sources(self):
        with self.o.pool():
            return sorted(n for n, _ in self.listed())

    def open(self, name, quality):
        return SyphonReceiver(self, name, quality)


class SyphonReceiver:
    def __init__(self, syphon, name, quality):
        self.y, self.name, self.quality = syphon, name, quality
        self.client = self.target = self.buffer = None
        self.size, self.last, self.sent, self.looked = None, None, 0.0, 0.0
        self.queue = syphon.o(syphon.device, "newCommandQueue")

    def capture(self, timeout):
        """The next picture as (width, height, RGBA bytes), the same one again now and then while it stands still,
        or None. A program that goes and comes back is found again by its name."""
        o, end = self.y.o, time.monotonic() + timeout
        while True:
            with o.pool():
                now = time.monotonic()
                if self.client and not o(self.client, "isValid", res=C.c_bool):
                    self._drop()
                if not self.client and now - self.looked > 0.3:
                    self.looked = now
                    d = next((d for n, d in self.y.listed() if n == self.name), None)
                    if d:
                        self.client = o(o(o.cls("SyphonMetalClient"), "alloc"), "initWithServerDescription:device:options:newFrameHandler:",
                                        d, self.y.device, None, None)
                if self.client and now - self.sent >= 1 / RATES[self.quality] - 0.002:
                    if o(self.client, "hasNewFrame", res=C.c_bool):
                        pic = o(self.client, "newFrameImage")
                        if pic:
                            try:
                                self.last, self.sent = self._read(pic) or self.last, now
                            finally:
                                o(pic, "release", res=None)
                            return self.last
                    elif self.last and now - self.sent > REPEAT:
                        self.sent = now
                        return self.last
            if now >= end:
                return None
            time.sleep(0.002 if self.client else 0.05)

    def _read(self, pic):
        o, dev, N = self.y.o, self.y.device, C.c_size_t
        w, h = o(pic, "width", res=N), o(pic, "height", res=N)
        if not w or not h:
            return None
        size = tw, th = small(w, h, self.quality)
        if size != self.size:
            self._let_go()
            d = o(o.cls("MTLTextureDescriptor"), "texture2DDescriptorWithPixelFormat:width:height:mipmapped:", 70, tw, th, False, types=(N, N, N, C.c_bool))
            o(d, "setUsage:", 4, res=None, types=(N,))         # drawn into
            o(d, "setStorageMode:", 2, res=None, types=(N,))   # on the graphics card only
            self.target = o(dev, "newTextureWithDescriptor:", d)
            self.buffer = o(dev, "newBufferWithLength:options:", tw * th * 4, 0, types=(N, N))
            if not self.target or not self.buffer:
                return None
            self.size = size
        p = o(o.cls("MTLRenderPassDescriptor"), "renderPassDescriptor")
        a = o(o(p, "colorAttachments"), "objectAtIndexedSubscript:", 0, types=(N,))
        o(a, "setTexture:", self.target, res=None)
        o(a, "setLoadAction:", 0, res=None, types=(N,))
        o(a, "setStoreAction:", 1, res=None, types=(N,))
        cmd = o(self.queue, "commandBuffer")
        e = o(cmd, "renderCommandEncoderWithDescriptor:", p)
        o(e, "setRenderPipelineState:", self.y.pipe, res=None)
        o(e, "setFragmentTexture:atIndex:", pic, 0, res=None, types=(C.c_void_p, N))
        o(e, "drawPrimitives:vertexStart:vertexCount:", 3, 0, 3, res=None, types=(N, N, N))
        o(e, "endEncoding", res=None)
        b = o(cmd, "blitCommandEncoder")
        o(b, "copyFromTexture:sourceSlice:sourceLevel:sourceOrigin:sourceSize:toBuffer:destinationOffset:destinationBytesPerRow:destinationBytesPerImage:",
          self.target, 0, 0, Size3(0, 0, 0), Size3(tw, th, 1), self.buffer, 0, tw * 4, tw * th * 4, res=None,
          types=(C.c_void_p, N, N, Size3, Size3, C.c_void_p, N, N, N))
        o(b, "endEncoding", res=None)
        o(cmd, "commit", res=None)
        o(cmd, "waitUntilCompleted", res=None)
        if o(cmd, "status", res=N) != 4:
            return None
        return tw, th, C.string_at(o(self.buffer, "contents"), tw * th * 4)

    def _let_go(self):
        for x in (self.target, self.buffer):
            if x:
                self.y.o(x, "release", res=None)
        self.target = self.buffer = self.size = None

    def _drop(self):
        self.y.o(self.client, "stop", res=None)
        self.y.o(self.client, "release", res=None)
        self.client = self.last = None

    def close(self):
        with self.y.o.pool():
            if self.client:
                self._drop()
            self._let_go()
            if self.queue:
                self.y.o(self.queue, "release", res=None)
                self.queue = None


# --------------------------------------------------------------------------- Spout

# SpoutLibrary.dll gives a C++ object, whose functions are called by their place in its table. The places are the ones
# Microsoft's compiler gives SpoutLibrary.h of 2.007.018 (printed by clang for x86_64-pc-windows-msvc,
# -fdump-vtable-layouts). Counting the lines of the header gives wrong ones: functions of one name (GetName) go together.
SPOUT = {
    "SetReceiverName": (16, None, [C.c_char_p]), "ReleaseReceiver": (18, None, []),
    "ReceiveImage": (20, C.c_bool, [C.c_void_p, C.c_uint, C.c_bool, C.c_uint]),
    "IsUpdated": (21, C.c_bool, []), "IsFrameNew": (23, C.c_bool, []),
    "GetSenderWidth": (25, C.c_uint, []), "GetSenderHeight": (26, C.c_uint, []),
    "GetSenderCount": (58, C.c_int, []), "GetSender": (59, C.c_bool, [C.c_int, C.c_char_p, C.c_int]),
    "CreateOpenGL": (92, C.c_bool, [C.c_void_p]), "CloseOpenGL": (93, C.c_bool, []),
    "DisableLogs": (119, None, []), "Release": (168, None, []),
}
GL_RGBA = 0x1908


def spout_paths():
    """Where SpoutLibrary.dll may be, most likely first."""
    env = os.environ.get("NOUPIX_SPOUT_LIB")
    return [env] if env else [os.path.join(os.path.expanduser("~"), ".noupix", "spout", "SpoutLibrary.dll"), native("spout", "SpoutLibrary.dll")]


class SpoutObject:
    """One SPOUTLIBRARY object: spout("IsUpdated")."""

    def __init__(self, lib):
        self.p = lib.GetSpout()
        if not self.p:
            raise OSError("Spout gave no receiver")
        table = C.cast(C.cast(self.p, C.POINTER(C.c_void_p))[0], C.POINTER(C.c_void_p))
        self.f = {n: C.CFUNCTYPE(res, C.c_void_p, *args)(table[at]) for n, (at, res, args) in SPOUT.items()}

    def __call__(self, name, *args):
        return self.f[name](self.p, *args)


class Spout:
    """Programs sending with Spout, and their pictures."""

    def __init__(self):
        self.lib, self.note, self.lock = None, "", threading.Lock()
        why = ""
        for p in spout_paths():
            if not os.path.exists(p):
                continue
            try:
                lib = C.CDLL(p)
                lib.GetSpout.restype, lib.GetSpout.argtypes = C.c_void_p, []
                self.list = SpoutObject(lib)
                self.list("DisableLogs")
                self.lib = lib
                return
            except (OSError, AttributeError) as e:
                why = " The one found couldn't be used: %s" % str(e)[:200]
        self.note = ("Spout isn't set up for nouPix. Put SpoutLibrary.dll (the 64-bit one in the Spout SDK's binaries, MD folder, version 2.007.018) "
                     "in the folder .noupix\\spout in your home folder, then restart nouPix.%s" % why)

    def run(self, alive):
        while alive():
            time.sleep(0.25)

    def sources(self):
        with self.lock:
            out, name = set(), C.create_string_buffer(256)
            for i in range(max(0, min(256, self.list("GetSenderCount")))):
                if self.list("GetSender", i, name, 256) and name.value:
                    out.add(name.value.decode("utf-8", "replace"))
            return sorted(out)

    def open(self, name, quality):
        return SpoutReceiver(self, name, quality)


class SpoutReceiver:
    """Made, used and closed on one thread: its OpenGL is that thread's."""

    def __init__(self, spout, name, quality):
        self.name, self.quality = name, quality
        self.s = SpoutObject(spout.lib)
        self.gl = self.s("CreateOpenGL", None)
        self.s("SetReceiverName", name.encode("utf-8"))
        self.buffer, self.size, self.last, self.sent = None, None, None, 0.0

    def capture(self, timeout):
        s, end = self.s, time.monotonic() + timeout
        while self.gl:
            now = time.monotonic()
            if now - self.sent >= 1 / RATES[self.quality] - 0.002:
                ok = s("ReceiveImage", self.buffer, GL_RGBA, False, 0)
                if not ok:
                    self.last = None if self.buffer else self.last
                elif s("IsUpdated"):   # a new program, or a new size: a buffer for it, filled the next time
                    w, h = self.size = s("GetSenderWidth"), s("GetSenderHeight")
                    self.buffer = C.create_string_buffer(w * h * 4) if 0 < w <= 16384 and 0 < h <= 16384 else None
                    continue
                elif self.buffer and s("IsFrameNew"):
                    self.sent, self.last = now, self._small()
                    return self.last
                elif self.last and now - self.sent > REPEAT:
                    self.sent = now
                    return self.last
            if now >= end:
                return None
            time.sleep(0.002 if self.last else 0.02)
        time.sleep(timeout)
        return None

    def _small(self):
        """Every n-th pixel of every n-th row, shown on black (some programs leave the alpha at 0)."""
        w, h = self.size
        k = -(-w // WIDTHS[self.quality])
        data = self.buffer.raw[:w * h * 4]
        if k > 1:
            px = memoryview(data).cast("I")
            data = b"".join(px[y * w:y * w + w:k].tobytes() for y in range(0, h, k))
            w, h = len(range(0, w, k)), len(range(0, h, k))
        data = bytearray(data)
        data[3::4] = b"\xff" * (w * h)
        return w, h, bytes(data)

    def close(self):
        self.s("ReleaseReceiver")
        if self.gl:
            self.s("CloseOpenGL")
        self.s("Release")


# --------------------------------------------------------------------------- the helper process

def helper():
    """Answers the bridge (ShareProcess in noupix.py), in the words OMT's helper uses: one JSON object a line in,
    length | 'J' and JSON, or 'F' | receiver, width, height | RGBA out."""
    out = os.fdopen(os.dup(1), "wb")   # whatever else writes to the output goes to the error output
    os.dup2(2, 1)
    wlock, rxs = threading.Lock(), {}

    def put(kind, *body):
        with wlock:
            out.write(struct.pack(">I", sum(map(len, body)) + 1) + kind)
            for b in body:
                out.write(b)
            out.flush()

    def say(m):
        put(b"J", json.dumps(m).encode("utf-8"))

    def receive(rid, name, quality):
        rx = video.open(name, quality)
        try:
            while rid in rxs:
                f = rx.capture(0.25)
                if f and rid in rxs:
                    put(b"F", struct.pack(">III", rid, f[0], f[1]), f[2])
        finally:
            rx.close()

    def listen():
        for line in sys.stdin.buffer:
            try:
                m = json.loads(line.decode("utf-8"))
            except ValueError:
                continue
            if m.get("op") == "find":
                say({"re": "find", "sources": video.sources() if video.lib else []})
            elif m.get("op") == "open":
                rid = int(m.get("rid", 0))
                if video.lib:
                    rxs[rid] = True
                    threading.Thread(target=receive, args=(rid, str(m.get("name", "")), max(0, min(2, int(m.get("hq") or 0)))), daemon=True).start()
                say({"re": "open%d" % rid, "ok": bool(video.lib)})
            elif m.get("op") == "close":
                rxs.pop(int(m.get("rid", 0)), None)
        os._exit(0)   # the bridge has gone

    video = Syphon() if PROTO == "syphon" else Spout()
    say({"re": "hello", "ok": bool(video.lib), "note": video.note})
    threading.Thread(target=listen, daemon=True).start()
    if video.lib:
        video.run(lambda: True)
    threading.Event().wait()
