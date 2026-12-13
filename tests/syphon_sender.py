# A program sending with Syphon, for the tests: a real Syphon server on Metal, its picture in colours it is told.
#   python3 syphon_sender.py <name> <width> <height> [--seconds N] [--fps N]
# On its input, a line "r g b r g b": the top half left and right; the bottom half is always blue-ish (0 0 128).
# "stamp" writes the time into the picture's first pixels, "still" stops sending new pictures, "stop" ends.
import ctypes as C, os, shutil, sys, tempfile, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
import sharedvideo as V

class Rect(C.Structure): _fields_ = [("x", C.c_double), ("y", C.c_double), ("w", C.c_double), ("h", C.c_double)]
class Region(C.Structure): _fields_ = [("o", V.Size3), ("s", V.Size3)]

def main(name, w, h, fps=60.0):
    # a Syphon server needs its shaders beside the library, as in Syphon.framework: put together here
    tmp = tempfile.mkdtemp(); fw = os.path.join(tmp, "Syphon.framework"); os.makedirs(os.path.join(fw, "Resources"))
    shutil.copy(V.native("syphon", "Syphon.dylib"), os.path.join(fw, "Syphon"))
    shutil.copy(os.path.join(ROOT, "tests", "syphon_server.metallib"), os.path.join(fw, "Resources", "default.metallib"))
    open(os.path.join(fw, "Resources", "Info.plist"), "w").write('<?xml version="1.0"?><plist version="1.0"><dict><key>CFBundleExecutable</key><string>Syphon</string><key>CFBundleIdentifier</key><string>info.v002.Syphon</string><key>CFBundlePackageType</key><string>FMWK</string></dict></plist>')
    o = V.ObjC(); N = C.c_size_t
    metal = C.CDLL("/System/Library/Frameworks/Metal.framework/Metal"); cf = C.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    C.CDLL(os.path.join(fw, "Syphon")); metal.MTLCreateSystemDefaultDevice.restype = C.c_void_p
    st = {"c": [255, 0, 0, 0, 255, 0], "new": True, "stamp": False, "still": False, "up": True}
    def read():
        for l in sys.stdin:
            l = l.strip()
            if l == "stop": break
            if l in ("stamp", "still"): st[l] = True
            elif l: st["c"] = list(map(int, l.split())); st["still"] = False
            st["new"] = True
        st["up"] = False
    threading.Thread(target=read, daemon=True).start()
    with o.pool():
        dev = metal.MTLCreateSystemDefaultDevice(); q = o(dev, "newCommandQueue")
        srv = o(o(o.cls("SyphonMetalServer"), "alloc"), "initWithName:device:options:", o.string(name), dev, None)
        d = o(o.cls("MTLTextureDescriptor"), "texture2DDescriptorWithPixelFormat:width:height:mipmapped:", 80, w, h, False, types=(N, N, N, C.c_bool))
        tex = o(dev, "newTextureWithDescriptor:", d)
    mode = C.c_void_p.in_dll(cf, "kCFRunLoopDefaultMode"); cf.CFRunLoopRunInMode.argtypes = [C.c_void_p, C.c_double, C.c_ubyte]
    print("SENDING", flush=True)
    nxt, buf = time.monotonic(), None
    while st["up"]:
        with o.pool():
            if st["new"]:
                st["new"] = False; c = st["c"]
                top = bytes([c[2], c[1], c[0], 255]) * (w // 2) + bytes([c[5], c[4], c[3], 255]) * (w - w // 2)   # BGRA
                # Syphon keeps the bottom row first: this is what OpenGL programs send
                buf = bytearray(bytes([128, 0, 0, 255]) * w * (h - h // 2) + top * (h // 2))
            if not st["still"]:
                if st["stamp"]:
                    t = int(time.time() * 1000) & 0xffffffff; k = max(1, w // 40)
                    row = b"".join(bytes([255 if t >> i & 1 else 0] * 3 + [255]) * k for i in range(32))
                    for y in range(h - h // 10, h): buf[y * w * 4:y * w * 4 + len(row)] = row
                o(tex, "replaceRegion:mipmapLevel:withBytes:bytesPerRow:", Region(V.Size3(0, 0, 0), V.Size3(w, h, 1)), 0, bytes(buf), w * 4, res=None, types=(Region, N, C.c_char_p, N))
                cmd = o(q, "commandBuffer")
                o(srv, "publishFrameTexture:onCommandBuffer:imageRegion:flipped:", tex, cmd, Rect(0, 0, w, h), False, res=None, types=(C.c_void_p, C.c_void_p, Rect, C.c_bool))
                o(cmd, "commit", res=None)
            nxt = max(nxt + 1 / fps, time.monotonic() - 0.1)
            while True:
                left = nxt - time.monotonic()
                cf.CFRunLoopRunInMode(mode, max(0.0, min(left, 0.05)), 0)
                if left <= 0: break
                if left > 0.002: time.sleep(min(left, 0.002))
    with o.pool(): o(srv, "stop", res=None)
    cf.CFRunLoopRunInMode(mode, 0.2, 0); shutil.rmtree(tmp, ignore_errors=True)

if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), float(sys.argv[sys.argv.index("--fps") + 1]) if "--fps" in sys.argv else 60.0)
