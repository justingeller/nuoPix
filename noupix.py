#!/usr/bin/env python3
"""
JGPix - local server and Art-Net bridge.

Browsers cannot send UDP, so this script does the network side:
  * serves the mapper interface (index.html) on http://127.0.0.1:<port>/
  * opens it in its own Chrome/Edge window, which keeps running when hidden
  * receives pixel frames from the interface over a WebSocket
  * sends them to your controllers as Art-Net ArtDmx packets (UDP 6454)
  * runs ArtPoll discovery and reports the nodes it finds
  * with Remote control on (Settings), lets phones, tablets and other computers on the network use it too
  * receives NDI and OMT video streams for the interface, when their libraries are installed, and what other programs
    on this computer share with Syphon or Spout (sharedvideo.py)

Python 3.8+ and the standard library only. No installs needed.

    python3 noupix.py                    # start and open it in its own browser window
    python3 noupix.py --port 9000        # different web port
    python3 noupix.py --bind-ip 2.0.0.10 # send Art-Net from a specific network card
    python3 noupix.py --default-browser  # use your normal browser instead of its own window
    python3 noupix.py --no-browser
    python3 noupix.py --background       # no terminal needed: see BACKGROUND below

The downloadable apps (desktop/) are an Electron window around the interface. They run this script,
packed with PyInstaller (noupix.spec), with --embedded.
"""

import argparse
import base64
import hashlib
import hmac
import html
import http.client
import http.server
import json
import os
import platform
import re
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import uuid
import webbrowser

import recording
import sharedvideo

VERSION = "1.7.0"
HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
ARTNET_PORT = 6454
WS_GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
ARTNET_ID = b"Art-Net\x00"
OP_POLL, OP_POLL_REPLY, OP_DMX, OP_SYNC = 0x2000, 0x2100, 0x5000, 0x5200
HOLD_AFTER = 1.0   # seconds without frames from the page before the bridge starts repeating the last one
HOLD_EVERY = 0.5   # how often the held frame is repeated, so controllers don't time out
POLL_AGAIN = 0.25  # seconds before each ArtPoll goes out a second time
POLL_WAIT = 4.0    # seconds a Discover waits for answers: a device on a network it asked that didn't answer is gone
MOVED_AFTER = 2.0  # a device (by its MAC) answering from a new address: its old address, quiet this long, is let go
WS_SILENT = 10.0   # seconds a window may not answer the bridge's pings before it is taken as gone

# sACN (ANSI E1.31), sent instead of Art-Net when the project says so: the same universes, numbered from 1 (the page's
# universe 0 is sACN universe 1), to each controller's address or to the universe's multicast group (239.255.hi.lo).
SACN_PORT = 5568
SACN_ROOT = b"\x00\x10\x00\x00ASC-E1.17\x00\x00\x00"   # preamble size, post-amble size, ACN packet identifier
SACN_MAX_UNIVERSE = 63999
SACN_DISCOVERY = "239.255.250.214"   # universe 64214: where sources list the universes they send, every 10 s
SACN_DISCOVERY_EVERY = 10.0
# who sends: the same on this computer every time (E1.31 asks a source to keep its CID), and a name desks can show
SACN_CID = uuid.uuid5(uuid.NAMESPACE_DNS, "noupix." + socket.gethostname()).bytes
SACN_SOURCE = ("JGPix " + socket.gethostname()).encode("utf-8")[:63].decode("utf-8", "ignore").encode("utf-8").ljust(64, b"\x00")


def sacn_group(universe):
    """The multicast address of an sACN universe."""
    return "239.255.%d.%d" % (universe >> 8, universe & 0xFF)


def sacn_packet(universe, data, seq, priority=100, options=0):
    """An E1.31 data packet: root, framing and DMP layers, then the start code (0) and the channels."""
    n = len(data)
    return (SACN_ROOT + struct.pack(">HI", 0x7000 | (110 + n), 0x04) + SACN_CID
            + struct.pack(">HI", 0x7000 | (88 + n), 0x02) + SACN_SOURCE
            + struct.pack(">BHBBH", priority, 0, seq, options, universe)
            + struct.pack(">HBBHHH", 0x7000 | (11 + n), 0x02, 0xA1, 0, 1, n + 1) + b"\x00" + bytes(data))


def sacn_discovery(universes, page=0, last=0):
    """An E1.31 universe discovery packet: the universes this source sends (at most 512 on a page)."""
    n = len(universes)
    return (SACN_ROOT + struct.pack(">HI", 0x7000 | (104 + 2 * n), 0x08) + SACN_CID
            + struct.pack(">HI", 0x7000 | (82 + 2 * n), 0x02) + SACN_SOURCE + b"\x00" * 4
            + struct.pack(">HIBB", 0x7000 | (8 + 2 * n), 0x01, page, last) + b"".join(struct.pack(">H", u) for u in universes))


# DDP (Distributed Display Protocol, 3waylabs): a controller's channels as one run of bytes from 0, in UDP packets to
# port 4048 of a 10-byte header and at most 1440 bytes (480 RGB or 360 RGBW pixels). WLED, Advatek, Falcon and
# others take it. Header: flags (version 1, push on the frame's last packet), a sequence number 1..15, the data type
# (RGB or RGBW, 8 bits each), the destination (1: the display), the offset and the length.
DDP_PORT = 4048
DDP_CHUNK = 1440
DDP_RGB, DDP_RGBW = 0x0B, 0x1B
DDP_DISPLAY = 1


def ddp_packet(offset, data, seq, kind=DDP_RGB, push=True):
    """A DDP data packet: the header, then the channels from offset."""
    return struct.pack(">BBBBIH", 0x40 | (0x01 if push else 0), seq & 0x0F, kind, DDP_DISPLAY, offset, len(data)) + bytes(data)


def log(msg):
    try:
        print("  %s  %s" % (time.strftime("%H:%M:%S"), msg), flush=True)
    except (OSError, ValueError):  # the terminal or the app that read the output is gone
        pass


# --------------------------------------------------------------------------- Art-Net

class ArtNet:
    def __init__(self, bind_ip="0.0.0.0", bind_port=ARTNET_PORT):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # No SO_REUSEADDR: on Windows it lets two programs share UDP 6454, and then neither reliably
        # receives. Without it, a busy port is detected and nouPix falls back to sending without discovery.
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        if hasattr(socket, "SIO_UDP_CONNRESET"):  # Windows: ignore ICMP port-unreachable resets
            try:
                self.sock.ioctl(socket.SIO_UDP_CONNRESET, False)
            except (OSError, ValueError):
                pass
        self.bind_error = None
        try:
            self.sock.bind((bind_ip, bind_port))
        except OSError as e:
            self.bind_error = "port %d unavailable (%s) - is another Art-Net app running?" % (bind_port, e.strerror or e)
            self.sock.bind((bind_ip, 0))
        self.bind_ip, self.bind_port = self.sock.getsockname()
        if self.bind_ip not in ("0.0.0.0", ""):   # sACN's multicast goes out of the network card chosen, too
            try:
                self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(self.bind_ip))
            except OSError:
                pass
        # Replies to ArtPoll arrive on 6454, so discovery only works when we own that port.
        self.discovery = self.bind_port == ARTNET_PORT
        self.discovery_note = "" if self.discovery else (
            self.bind_error or "listening on UDP %d instead of %d (--bind-port)" % (self.bind_port, ARTNET_PORT))
        self.seq = {}
        self.sacn_seq, self.sacn_streams, self.sacn_priority, self.sacn_listed = {}, {}, 100, 0.0
        self.ddp_seq = {}
        # Frames come from the page's connection, and from the hold loop when the page stalls: one at a time
        self.send_lock = threading.Lock()
        self.packets = 0
        self.frames = 0
        self.last_frame = 0.0
        self.errors = 0
        self.last_error = ""
        self.nodes = {}
        self.listeners = set()
        self.wled = WledFinder(self.found)   # WLEDs set to sACN never hear ArtPoll: found by mDNS
        self.owner = None  # the window allowed to send: the last one that switched Art-Net on
        self.held = None   # last frame from the owner, repeated if the window stalls
        self.dmx_in = None  # ArtDmx that comes in: ControlIn's, while DMX in is on
        self.sent = {}      # universe -> the channels of the last ArtDmx this bridge sent on it
        self.holding = False
        self.playback = None   # Player mode: a recording played in the window's place (recording.py)
        self.trigger = Trigger(self)
        threading.Thread(target=self._recv_loop, daemon=True).start()
        threading.Thread(target=self._hold_loop, daemon=True).start()

    def set_output(self, ws, on):
        if on:
            if self.owner is not None and self.owner is not ws:
                self.owner.send_json({"t": "takeover"})  # two windows must not fight over the same universes
            self.owner, self.held, self.last_frame = ws, None, time.time()
        elif self.owner is ws:
            self.release(ws)

    def release(self, ws):
        """The window stops driving the lights (output off, closed, gone): sACN receivers are told at once."""
        if self.owner is ws:
            self.owner = None
            if not (self.playback and self.playback.rec):   # (a recording goes on without the window)
                self.end_sacn()

    def frame_from(self, ws, payload):
        if ws is not self.owner:
            return
        if self.playback:
            payload = self.playback.live(payload)
            if payload is None:   # a recording plays instead
                self.held = None
                return
        self.send_frame(payload, getattr(ws, "sacn_priority", 100))
        self.frames += 1
        self.held, self.held_priority, self.last_frame = payload, getattr(ws, "sacn_priority", 100), time.time()
        if self.holding:
            self.holding = False
            log("Frames from the JGPix window resumed.")

    def send_frame(self, p, priority=100):
        # [u8 type=1][u8 flags][u16 count] then count x ([4 ip][u16 universe][u16 length][data])
        # flags: 1 ArtSync after the frame (to the Art-Net universes' addresses), 2 every universe as sACN (pages from
        # before 1.3.2), 4 sACN to multicast groups, 8 each universe says its protocol: the length's top bit set for sACN,
        # bit 14 for DDP (then bit 13: RGBW pixels, and the length the channels used of the 512 that follow)
        if len(p) < 4 or p[0] != 1:
            return
        flags, count = p[1], struct.unpack_from("<H", p, 2)[0]
        mixed = bool(flags & 8)
        off, ips, streams, runs = 4, [], {}, {}
        with self.send_lock:
            for _ in range(count):
                if off + 8 > len(p):
                    break
                ip = socket.inet_ntoa(p[off:off + 4])
                uni, n = struct.unpack_from("<HH", p, off + 4)
                sacn = bool(n & 0x8000) if mixed else bool(flags & 2)
                ddp, rgbw = mixed and bool(n & 0x4000), bool(n & 0x2000)
                n &= 0x1FFF if mixed else 0x7FFF
                off += 8
                data = p[off:off + min(n, 512)]   # a universe carries at most 512 channels
                if self.trigger.now and not ddp:
                    data = self.trigger.put(ip, uni, sacn, flags & 4, data)
                off += 512 if ddp else n   # (a DDP universe's length says how many of its 512 channels are used)
                if ddp:
                    runs.setdefault(ip, []).append((uni, data, rgbw))
                    continue
                if sacn:
                    u = uni + 1
                    if u <= SACN_MAX_UNIVERSE:
                        key = (sacn_group(u) if flags & 4 else ip, u)
                        streams[key] = data
                        self.send_sacn(key, data, priority)
                    continue
                self.send_dmx(ip, uni, data)
                if ip not in ips:
                    ips.append(ip)
            for ip, parts in runs.items():
                self.send_ddp(ip, parts)
            if flags & 1 and ips:
                self.send_sync(ips)
            # sACN streams no longer sent (a universe unpatched, multicast switched, back to Art-Net) are ended
            self.sacn_priority = priority
            for key in [k for k in self.sacn_streams if k not in streams]:
                self._end_stream(key)
            self.sacn_streams = streams
            if streams and time.monotonic() - self.sacn_listed >= SACN_DISCOVERY_EVERY:
                self.sacn_listed = time.monotonic()
                self.send_sacn_discovery(sorted({u for _, u in streams}))

    def _hold_loop(self):
        # If the page stops sending (window minimised, asleep, busy) keep repeating its last frame,
        # so controllers that blank on signal loss keep showing the last look.
        last = 0.0
        while True:
            time.sleep(0.1)
            now = time.time()
            if self.owner is None or not self.owner.alive or self.held is None or now - self.last_frame < HOLD_AFTER:
                continue
            if not self.holding:
                self.holding = True
                log("No frames from the JGPix window for %.0f s: repeating the last frame. "
                    "Is the window minimised, or the computer asleep?" % HOLD_AFTER)
            if now - last >= HOLD_EVERY:
                last = now
                self.send_frame(self.held, getattr(self, "held_priority", 100))

    def send_dmx(self, ip, universe, data):
        key = (ip, universe)
        seq = self.seq.get(key, 0) % 255 + 1  # 1..255, 0 means "sequencing off"
        self.seq[key] = seq
        n = len(data)
        if n % 2:
            data = data + b"\x00"
            n += 1
        pkt = (ARTNET_ID + struct.pack("<H", OP_DMX) + bytes((0, 14, seq, 0, universe & 0xFF, (universe >> 8) & 0x7F))
               + struct.pack(">H", n) + data)
        self.sent[universe & 0x7FFF] = pkt[18:]   # what went out last on it: DMX in knows its own packets by it
        try:
            self.sock.sendto(pkt, (ip, ARTNET_PORT))
            self.packets += 1
        except OSError as e:
            self.errors += 1
            self.last_error = "%s: %s" % (ip, e.strerror or e)

    def send_ddp(self, ip, parts):
        """A DDP controller's channels: its universes, 512 channels each from 0, are one run of bytes, sent in packets of
        at most DDP_CHUNK bytes; the last one says push (show the frame now)."""
        run = bytearray(512 * (max(u for u, _, _ in parts) + 1))
        for u, data, _ in parts:
            run[u * 512:u * 512 + len(data)] = data
        end = max(u * 512 + len(data) for u, data, _ in parts)
        seq = self.ddp_seq.get(ip, 0) % 15 + 1   # 1..15, 0 means "not sequenced"
        self.ddp_seq[ip] = seq
        kind = DDP_RGBW if any(r for _, _, r in parts) else DDP_RGB
        for at in range(0, max(end, 1), DDP_CHUNK):
            chunk = bytes(run[at:min(end, at + DDP_CHUNK)])
            last = at + DDP_CHUNK >= end
            try:
                self.sock.sendto(ddp_packet(at, chunk, seq, kind, last), (ip, DDP_PORT))
                self.packets += 1
            except OSError as e:
                self.errors += 1
                self.last_error = "%s: %s" % (ip, e.strerror or e)

    def send_sacn(self, key, data, priority, options=0):
        dest, universe = key
        seq = (self.sacn_seq.get(key, -1) + 1) & 0xFF
        self.sacn_seq[key] = seq
        try:
            self.sock.sendto(sacn_packet(universe, data, seq, priority, options), (dest, SACN_PORT))
            self.packets += 1
        except OSError as e:
            self.errors += 1
            self.last_error = "%s: %s" % (dest, e.strerror or e)

    def _end_stream(self, key):
        # E1.31 6.2.6: three packets with Stream_Terminated, so receivers let go now instead of after 2.5 s
        data = self.sacn_streams.get(key, b"")
        for _ in range(3):
            self.send_sacn(key, data, self.sacn_priority, 0x40)
        self.sacn_seq.pop(key, None)

    def end_sacn(self):
        with self.send_lock:
            for key in list(self.sacn_streams):
                self._end_stream(key)
            self.sacn_streams = {}

    def send_sacn_discovery(self, universes):
        pages = [universes[i:i + 512] for i in range(0, len(universes), 512)] or [[]]
        for i, page in enumerate(pages):
            try:
                self.sock.sendto(sacn_discovery(page, i, len(pages) - 1), (SACN_DISCOVERY, SACN_PORT))
                self.packets += 1
            except OSError as e:
                self.errors += 1
                self.last_error = "%s: %s" % (SACN_DISCOVERY, e.strerror or e)

    def send_sync(self, ips):
        pkt = ARTNET_ID + struct.pack("<H", OP_SYNC) + bytes((0, 14, 0, 0))
        for ip in ips:
            try:
                self.sock.sendto(pkt, (ip, ARTNET_PORT))
                self.packets += 1
            except OSError as e:
                self.errors += 1
                self.last_error = "%s: %s" % (ip, e.strerror or e)

    def poll(self, address, again=True):
        pkt = ARTNET_ID + struct.pack("<H", OP_POLL) + bytes((0, 14, 0, 0))
        try:
            self.sock.sendto(pkt, (address, ARTNET_PORT))
        except OSError as e:
            return "ArtPoll to %s failed: %s" % (address, e.strerror or e)
        # Once more shortly after: some firewalls on Windows (Avast's) drop the first packet between two addresses,
        # which can be this poll or a node's first reply. Nodes answer each poll; a node found twice is kept once.
        if again:
            t = threading.Timer(POLL_AGAIN, self.poll, (address, False))
            t.daemon = True
            t.start()
        return None

    def _recv_loop(self):
        while True:
            try:
                data, addr = self.sock.recvfrom(2048)
            except OSError:
                time.sleep(0.05)
                continue
            if len(data) < 10 or data[:8] != ARTNET_ID:
                continue
            if struct.unpack("<H", data[8:10])[0] == OP_POLL_REPLY:
                node = parse_poll_reply(data, addr)
                if node:
                    self.found(node)
            elif struct.unpack("<H", data[8:10])[0] == OP_DMX and self.dmx_in:
                self.dmx_in(data, addr)   # DMX in from a lighting desk (ControlIn)

    def found(self, node):
        """A device that answered: kept, and told to every window. A device that now answers from another address
        (a new IP set, or one from DHCP) is the same device: what it answered from before goes, so it isn't listed
        twice. Only when that address has been quiet a moment: a device that really answers on two keeps both."""
        mac = node.get("mac") or ""
        if mac and mac.strip("0:"):
            now = time.time()
            self.forget([k for k, n in list(self.nodes.items())
                         if n.get("mac") == mac and n.get("ip") != node["ip"] and now - n.get("seen", 0) > MOVED_AFTER])
        self.nodes["%s#%d" % (node["ip"], node["bindIndex"])] = node
        self.tell({"t": "node", "node": node})

    def tell(self, msg):
        for fn in list(self.listeners):
            try:
                fn(msg)
            except Exception:
                pass

    def forget(self, keys):
        keys = [k for k in keys if self.nodes.pop(k, None) is not None]
        if keys:
            self.tell({"t": "nodegone", "keys": keys})

    def prune(self, nets, since):
        """After a Discover: the devices on the networks it asked that didn't answer it are gone (switched off,
        unplugged, moved). Devices on other networks stay as they were."""
        def on(ip):
            try:
                a = struct.unpack(">I", socket.inet_aton(ip))[0]
            except OSError:
                return False
            for n in nets:
                try:
                    net, mask = (struct.unpack(">I", socket.inet_aton(n[k]))[0] for k in ("ip", "mask"))
                except (OSError, KeyError):
                    continue
                if a & mask == net & mask:
                    return True
            return False
        self.forget([k for k, n in list(self.nodes.items()) if n.get("seen", 0) < since and on(n.get("from") or n.get("ip") or "")])


class Trigger:
    """A DMX channel that tells another recorder (an ENTTEC S-Play) when to record: held at a value while the window
    records, 0 just before and after (js/record.js). Those recorders start when the channel rises to a threshold and
    stop when it falls, so the 0 before matters. Sent 40 times a second, whether the output is on or not; in a universe
    that goes out anyway it is put in that universe's own frames instead, so the two never take turns."""
    TAIL = 2.0   # seconds 0 is sent for, after it

    def __init__(self, art):
        self.art, self.now = art, None   # everything here happens with the sender's lock held
        self.seen = {}                   # (sACN?, address, universe) -> when a frame last carried it

    def message(self, ws, m):
        op = m.get("op")
        with self.art.send_lock:
            if op == "off":
                if self.now and self.now["ws"] is ws:
                    self.now["high"] = min(self.now["high"], time.monotonic() + max(0, min(1000, float(m.get("after") or 0))) / 1000)
                return
            uni, ch, val, sacn = int(m["uni"]), int(m["ch"]), int(m["val"]), bool(m.get("sacn"))
            ips = [str(ip) for ip in m.get("ips") or []][:64]
            if not (0 <= uni <= 32767 and 1 <= ch <= 512 and 0 <= val <= 255):
                return
            for ip in ips:
                socket.inet_aton(ip)
            if sacn and m.get("multicast"):
                ips = [sacn_group(uni + 1)]
            t = time.monotonic()
            # ready: 0 until it is on; test: a second at 0, a second on
            start, high = {"ready": (float("inf"), float("inf")), "on": (t, float("inf")), "test": (t + 1, t + 2)}.get(op, (None, None))
            if start is None:
                return
            ips, was = list(dict.fromkeys(ips)), self.now
            same = bool(was) and (was["uni"], was["sacn"], was["ips"]) == (uni, sacn, ips)
            if was and not same:
                self._end(keep=[(sacn, ip, uni) for ip in ips])
            self.now = {"ws": ws, "uni": uni, "ch": ch, "val": val, "sacn": sacn, "ips": ips,
                        # (a universe of the window's own frames shows itself by then, and is never sent black in between)
                        "from": was["from"] if same else t + 0.15, "start": start, "high": high, "priority": getattr(ws, "sacn_priority", 100)}
            self._send()
            if not getattr(self, "thread", None):
                self.thread = threading.Thread(target=self._loop, daemon=True)
                self.thread.start()

    def closed(self, ws):
        self.message(ws, {"op": "off"})

    def _value(self):
        n, t = self.now, time.monotonic()
        return n["val"] if n["start"] <= t < n["high"] else 0

    def put(self, ip, uni, sacn, multicast, data):
        """A universe of the window's frame, with the trigger in it if it is the trigger's (the lock is held)"""
        n = self.now
        dest = sacn_group(uni + 1) if sacn and multicast else ip
        if uni != n["uni"] or sacn != n["sacn"] or dest not in n["ips"]:
            return data
        self.seen[(sacn, dest, uni)] = time.monotonic()
        data = bytearray(bytes(data).ljust(n["ch"], b"\0"))
        data[n["ch"] - 1] = self._value()
        return bytes(data)

    def _send(self):
        n, t = self.now, time.monotonic()
        if t < n["from"]:
            return
        data = bytearray(512)
        data[n["ch"] - 1] = self._value()
        for ip in n["ips"]:
            if t - self.seen.get((n["sacn"], ip, n["uni"]), -9) < 0.5:
                continue
            if n["sacn"]:
                self.art.send_sacn((ip, n["uni"] + 1), bytes(data), n["priority"])
            else:
                self.art.send_dmx(ip, n["uni"], bytes(data))

    def _end(self, keep=()):
        n = self.now
        for ip in n["ips"] if n["sacn"] else ():
            key = (ip, n["uni"] + 1)
            if key in self.art.sacn_streams or (True, ip, n["uni"]) in keep:
                continue
            for _ in range(3):   # E1.31 6.2.6, as in _end_stream
                self.art.send_sacn(key, bytes(512), n["priority"], 0x40)
            self.art.sacn_seq.pop(key, None)
        self.now, self.seen = None, {}

    def _loop(self):
        while True:
            time.sleep(0.025)
            with self.art.send_lock:
                if not self.now:
                    self.thread = None
                    return
                if time.monotonic() > self.now["high"] + self.TAIL:
                    self._end()
                else:
                    self._send()


def reply_sacn(d):
    """Whether an ArtPollReply says its device takes sACN: GoodOutputA bit 0 set on all its output ports (some nodes set
    it on a port that isn't an output, or on one port of several, and still take Art-Net); one set wholly to sACN may
    list no outputs, and then any port says it."""
    nports = min(d[173], 4)
    out_ports = [i for i in range(nports) if d[174 + i] & 0x80]
    sacn = all(d[182 + i] & 0x01 for i in out_ports) if out_ports else any(d[182 + i] & 0x01 for i in range(nports))
    return bool(sacn)


def parse_poll_reply(d, addr):
    if len(d) < 197:
        return None
    text = lambda b: b.split(b"\x00")[0].decode("latin-1", "replace").strip()
    net, sub = d[18] & 0x7F, d[19] & 0x0F
    nports = min(d[173], 4)
    outs = []
    for i in range(nports):
        if d[174 + i] & 0x80:  # port can output DMX
            outs.append((net << 8) | (sub << 4) | (d[190 + i] & 0x0F))
    # Art-Net 4: an output port set to receive sACN instead of Art-Net (GoodOutputA bit 0, reply_sacn), and a node
    # that can switch between the two (Status2 bit 4). Older nodes leave both clear: Art-Net.
    status2 = d[212] if len(d) >= 213 else 0
    out_ports = [i for i in range(nports) if d[174 + i] & 0x80]
    sacn = reply_sacn(d)
    # A port on sACN reports its sACN universe, counted from 1 as sACN counts; nouPix counts universes from 0 inside
    # (sACN's one higher on the wire), so its universe 1 is 0 here. There is no sACN universe 0.
    if sacn:
        outs = [u - 1 for u in outs if u >= 1]
    return {
        "ip": socket.inet_ntoa(d[10:14]) if d[10:14] != b"\x00\x00\x00\x00" else addr[0],
        "from": addr[0],
        "shortName": text(d[26:44]),
        "longName": text(d[44:108]),
        "report": text(d[108:172]),
        "ports": nports,
        "outUniverses": outs,
        "mac": ":".join("%02x" % b for b in d[201:207]) if len(d) >= 207 else "",
        "bindIndex": d[211] if len(d) >= 212 else 0,
        "sacn": sacn,
        "oem": d[20] << 8 | d[21],
        "outPorts": len(out_ports),
        "canSwitch": bool(status2 & 0x10),
        "seen": time.time(),
    }


# --------------------------------------------------------------------------- WLED

# --------------------------------------------------------------------------- control in: OSC and DMX
# Other programs and lighting desks drive nouPix as MIDI controllers do. The bridge listens and passes what comes in to
# the window that switched it on, which maps it as it maps MIDI ({"t": "ctlin"} from the window sets it up):
#   OSC on a UDP port (8000 by default): every message, bundles opened, as {"t": "osc", "from", "m": [[address, args]]}
#   DMX in on one universe, Art-Net (on the socket that sends it, 6454) or sACN (5568, its multicast group joined):
#   the channels that changed, as {"t": "dmxin", "uni", "from", "ch": [[channel 1-512, value 0-255]]}; the first
#   packet from a desk gives where every channel is ("all"), so nothing jumps when a mapping starts.
OSC_PORT = 8000
SACN_IN_PORT = int(os.environ.get("NOUPIX_SACN_IN_PORT") or SACN_PORT)


def osc_string(d, i):
    end = d.index(b"\x00", i)
    return d[i:end].decode("utf-8", "replace"), (end + 4) & ~3


def parse_osc(d, depth=0):
    """The messages in an OSC packet, [(address, [args])]: a message, or a bundle of them (its time tag ignored: what
    comes in plays now). Numbers, strings and true/false; anything else is None. A packet that is no OSC gives []."""
    out = []
    try:
        if d[:8] == b"#bundle\x00":
            i = 16
            while i + 4 <= len(d) and depth < 8:
                n = struct.unpack(">i", d[i:i + 4])[0]
                if n <= 0 or i + 4 + n > len(d):
                    break
                out += parse_osc(d[i + 4:i + 4 + n], depth + 1)
                i += 4 + n
            return out
        if d[:1] != b"/":
            return []
        addr, i = osc_string(d, 0)
        args = []
        if i < len(d) and d[i:i + 1] == b",":
            tags, i = osc_string(d, i)
            for t in tags[1:]:
                if t == "i":
                    args.append(struct.unpack(">i", d[i:i + 4])[0]); i += 4
                elif t == "f":
                    v = struct.unpack(">f", d[i:i + 4])[0]; i += 4
                    args.append(v if v == v and abs(v) != float("inf") else 0.0)
                elif t == "h":
                    args.append(struct.unpack(">q", d[i:i + 8])[0]); i += 8
                elif t == "d":
                    v = struct.unpack(">d", d[i:i + 8])[0]; i += 8
                    args.append(v if v == v and abs(v) != float("inf") else 0.0)
                elif t in "sS":
                    s, i = osc_string(d, i); args.append(s)
                elif t == "b":
                    n = struct.unpack(">i", d[i:i + 4])[0]; i += 4 + ((n + 3) & ~3); args.append(None)
                elif t in "cmr":
                    i += 4; args.append(None)
                elif t == "T":
                    args.append(True)
                elif t == "F":
                    args.append(False)
                elif t in "NI":
                    args.append(None)
                elif t in "[]":
                    continue
                else:
                    break
        return [(addr, args)]
    except (ValueError, struct.error):
        return out


def osc_message(addr, *args):
    """An OSC message, for the tests and for answering: ints, floats, strings and True/False"""
    def pad(b):
        return b + b"\x00" * (4 - len(b) % 4)
    tags, data = ",", b""
    for a in args:
        if a is True or a is False:
            tags += "T" if a else "F"
        elif isinstance(a, int):
            tags += "i"; data += struct.pack(">i", a)
        elif isinstance(a, float):
            tags += "f"; data += struct.pack(">f", a)
        else:
            tags += "s"; data += pad(str(a).encode("utf-8"))
    return pad(addr.encode("utf-8")) + pad(tags.encode("utf-8")) + data


def parse_artdmx(d):
    """(universe, channels) of an ArtDmx packet, or None. The universe is Art-Net's 15 bits, as nouPix counts it."""
    if len(d) < 18 or d[:8] != ARTNET_ID or struct.unpack("<H", d[8:10])[0] != OP_DMX:
        return None
    n = struct.unpack(">H", d[16:18])[0]
    return d[14] | (d[15] & 0x7F) << 8, d[18:18 + min(n, 512)]


def parse_sacn(d):
    """(universe as nouPix counts it, one lower than on the wire, channels) of an E1.31 data packet with DMX in it
    (start code 0), or None: other start codes, preview data and a stream that ends are left alone."""
    if len(d) < 126 or d[4:16] != SACN_ROOT[4:16] or d[18:22] != b"\x00\x00\x00\x04" or d[40:44] != b"\x00\x00\x00\x02":
        return None
    if d[112] & 0xC0 or d[117] != 0x02 or d[125] != 0:   # preview (bit 7) or terminated (bit 6); DMP set property; start code
        return None
    count = struct.unpack(">H", d[123:125])[0]
    return struct.unpack(">H", d[113:115])[0] - 1, d[126:126 + max(0, min(count - 1, 512))]


class ControlIn:
    """OSC and DMX in, for the window that switched them on (one at a time, as Art-Net out has one)"""

    def __init__(self, art):
        self.art = art
        self.ws = None
        self.lock = threading.Lock()
        self.osc_sock, self.osc_port, self.osc_error, self.osc_from = None, 0, "", ""
        self.dmx, self.dmx_error, self.dmx_last, self.dmx_from, self.dmx_seen = None, "", None, "", 0.0
        self.sacn_sock, self.sacn_group = None, None
        self.artin_sock = None   # Art-Net in's own socket on 6454, when the sending one couldn't have it
        self.own, self.own_at = set(), 0.0
        self.others, self.others_told = {}, 0.0   # universe -> (address, when): DMX on universes not listened to
        art.dmx_in = self.artnet
        threading.Thread(target=self._watch, daemon=True).start()

    def configure(self, ws, msg):
        """{"t": "ctlin", "osc": {"on", "port"}, "dmx": {"on", "proto", "uni"}} from a window"""
        osc, dmx = msg.get("osc") or {}, msg.get("dmx") or {}
        with self.lock:
            self.ws = ws if (osc.get("on") or dmx.get("on")) else (None if self.ws is ws else self.ws)
            try:
                port = max(1, min(65535, int(osc.get("port") or OSC_PORT)))
            except (TypeError, ValueError):
                port = OSC_PORT
            if not osc.get("on"):
                self._close_osc()
            elif not self.osc_sock or self.osc_port != port:
                self._open_osc(port)
            if dmx.get("on"):
                try:
                    uni = max(0, min(32767, int(dmx.get("uni") or 0)))
                except (TypeError, ValueError):
                    uni = 0
                want = {"proto": "sacn" if dmx.get("proto") == "sacn" else "artnet", "uni": uni}
                if want != self.dmx:
                    self.dmx, self.dmx_last, self.dmx_from, self.dmx_seen, self.dmx_error = want, None, "", 0.0, ""
                    self.others = {}
                    self._close_sacn()
                    if want["proto"] == "sacn":
                        self._close_artin()
                        self._open_sacn(uni)
                    else:
                        self._artin()
            else:
                self.dmx = None
                self._close_sacn()
                self._close_artin()
        self.status(ws)

    def status(self, ws=None):
        ws = ws or self.ws
        if not ws:
            return
        live = bool(self.dmx) and time.time() - self.dmx_seen < 2.5
        ws.send_json({"t": "ctlin",
                      "osc": {"on": bool(self.osc_sock), "port": self.osc_port, "error": self.osc_error, "from": self.osc_from},
                      "dmx": {"on": bool(self.dmx), "error": self.dmx_error, "from": self.dmx_from, "live": live,
                              "others": [[u, ip] for u, (ip, t) in sorted(self.others.items()) if time.time() - t < 3][:8],
                              "artnetPort": self.art.bind_port}})

    def release(self, ws):
        with self.lock:
            if self.ws is ws:
                self.ws = None
                self._close_osc()
                self.dmx = None
                self._close_sacn()
                self._close_artin()

    def _tell(self, msg):
        ws = self.ws
        if ws:
            ws.send_json(msg)

    # OSC
    def _open_osc(self, port):
        self._close_osc()
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.bind(("0.0.0.0", port))
        except OSError as e:
            s.close()
            self.osc_error = "UDP %d is taken (%s): is another OSC program listening there?" % (port, e.strerror or e)
            self.osc_port = port
            return
        self.osc_sock, self.osc_port, self.osc_error, self.osc_from = s, port, "", ""
        threading.Thread(target=self._osc_loop, args=(s,), daemon=True).start()
        log("OSC: listening on UDP %d" % port)

    def _close_osc(self):
        s, self.osc_sock = self.osc_sock, None
        self.osc_error = ""
        if s:
            try:
                s.close()
            except OSError:
                pass

    def _osc_loop(self, s):
        while self.osc_sock is s:
            try:
                data, addr = s.recvfrom(65535)
            except OSError:
                break
            msgs = parse_osc(data)
            if not msgs:
                continue
            first = addr[0] != self.osc_from
            self.osc_from = addr[0]
            self._tell({"t": "osc", "from": addr[0], "m": [[a, x] for a, x in msgs[:64]]})
            if first:
                self.status()

    # DMX in
    def _is_own(self, addr, uni, data):
        """A packet this bridge sent to itself (to a broadcast address, or a controller on this computer): from this
        computer, from its own port, with what it last sent on that universe. Another program on this computer (QLC+,
        a visualiser) sending on another universe or other values is a desk like any other."""
        if addr[1] != self.art.bind_port or self.art.sent.get(uni) is None:
            return False
        now = time.time()
        if now - self.own_at > 10:
            self.own, self.own_at = set(local_ips()) | {"127.0.0.1"}, now
        return addr[0] in self.own and data[18:18 + len(self.art.sent[uni])] == self.art.sent[uni]

    def _other(self, uni, ip):
        """DMX coming in on another universe than the one listened to: the window says so, as the usual mistake is a
        universe counted from 1 on one side and from 0 on the other"""
        now = time.time()
        fresh = uni not in self.others or now - self.others[uni][1] > 3
        self.others[uni] = (ip, now)
        if fresh and now - self.others_told > 0.5:
            self.others_told = now
            self.status()

    def artnet(self, data, addr):
        d = self.dmx
        if not d or d["proto"] != "artnet":
            return
        got = parse_artdmx(data)
        if not got or self._is_own(addr, got[0], data):
            return
        if got[0] == d["uni"]:
            self._dmx(got[1], addr[0])
        else:
            self._other(got[0], addr[0])

    def _artin(self):
        """Art-Net in when 6454 was taken as nouPix started (another nouPix, QLC+, a visualiser), so its socket sends from
        another port: a socket of its own on 6454 as soon as that is free, tried again every few seconds (_watch)"""
        if not self.art.bind_error or self.artin_sock:
            self.dmx_error = ""
            return True
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.bind(("0.0.0.0", ARTNET_PORT))
        except OSError:
            s.close()
            self.dmx_error = ("Art-Net in needs UDP %d, and another program has it: another JGPix or nouPix (the app and "
                              "python noupix.py both open?), QLC+ or a visualiser. Quit it: JGPix listens as soon as "
                              "%d is free." % (ARTNET_PORT, ARTNET_PORT))
            return False
        self.artin_sock, self.dmx_error = s, ""
        threading.Thread(target=self._artin_loop, args=(s,), daemon=True).start()
        log("Art-Net in: listening on UDP %d" % ARTNET_PORT)
        return True

    def _artin_loop(self, s):
        while self.artin_sock is s:
            try:
                data, addr = s.recvfrom(2048)
            except OSError:
                break
            if len(data) >= 10 and data[:8] == ARTNET_ID and struct.unpack("<H", data[8:10])[0] == OP_DMX:
                self.artnet(data, addr)

    def _close_artin(self):
        s, self.artin_sock = self.artin_sock, None
        if s:
            try:
                s.close()
            except OSError:
                pass

    def _open_sacn(self, uni):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)   # desks and visualisers on this computer listen too
        if hasattr(socket, "SO_REUSEPORT"):
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
        try:
            s.bind(("0.0.0.0", SACN_IN_PORT))
        except OSError as e:
            s.close()
            self.dmx_error = "UDP %d is taken (%s)" % (SACN_IN_PORT, e.strerror or e)
            return
        group = sacn_group(uni + 1)
        for ip in ["0.0.0.0"] + [n["ip"] for n in network_interfaces()]:
            try:
                s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, socket.inet_aton(group) + socket.inet_aton(ip))
            except OSError:
                pass
        self.sacn_sock, self.sacn_group = s, group
        threading.Thread(target=self._sacn_loop, args=(s,), daemon=True).start()

    def _close_sacn(self):
        s, self.sacn_sock = self.sacn_sock, None
        if s:
            try:
                s.close()
            except OSError:
                pass

    def _sacn_loop(self, s):
        while self.sacn_sock is s:
            try:
                data, addr = s.recvfrom(1024)
            except OSError:
                break
            d = self.dmx
            got = parse_sacn(data)
            if d and got and data[22:38] != SACN_CID:   # not nouPix's own stream
                if got[0] == d["uni"]:
                    self._dmx(got[1], addr[0])
                else:
                    self._other(got[0], addr[0])

    def _dmx(self, vals, ip):
        vals = bytes(vals).ljust(512, b"\x00")
        last, self.dmx_last = self.dmx_last, vals
        was = time.time() - self.dmx_seen < 2.5
        self.dmx_seen, first = time.time(), ip != self.dmx_from or not was
        self.dmx_from = ip
        uni = self.dmx["uni"] if self.dmx else 0
        if last is None:
            self._tell({"t": "dmxin", "uni": uni, "from": ip, "all": list(vals)})
        else:
            ch = [[i + 1, vals[i]] for i in range(512) if vals[i] != last[i]]
            if ch:
                self._tell({"t": "dmxin", "uni": uni, "from": ip, "ch": ch})
        if first:
            self.status()

    def _watch(self):
        """Tells the window when the desk goes quiet (its values are held, and the window says so), and when DMX on
        other universes stops"""
        live = seen = False
        n = 0
        while True:
            time.sleep(1.0)
            n += 1
            d = self.dmx
            # 6454 taken: tried again every 3 s, and the window told once it listens
            if n % 3 == 0 and d and d["proto"] == "artnet" and self.art.bind_error and not self.artin_sock:
                with self.lock:
                    if self.dmx is d and self._artin():
                        self.status()
            now = bool(self.dmx) and time.time() - self.dmx_seen < 2.5
            others = any(time.time() - t < 3 for ip, t in list(self.others.values()))
            if now != live or others != seen:
                if not now and live:
                    self.dmx_last = None   # when it comes back, its first packet tells where everything is again
                live, seen = now, others
                self.status()


# A WLED set to E1.31 (sACN) listens on 5568 only, so it never hears ArtPoll on 6454, and sACN has no way to ask who
# is listening. WLED announces itself with mDNS instead (_wled._tcp), and its JSON API tells how it receives: so a
# Discover also asks mDNS, then reads each WLED's /json/info and /json/cfg. The question goes from an ordinary port,
# which mDNS answers straight back to that port ("legacy unicast", RFC 6762 6.7): no need for 5353, which the
# system's own mDNS service may hold. NOUPIX_MDNS=host:port sends it elsewhere (the tests' stand-in WLED).
MDNS_GROUP = ("224.0.0.251", 5353)
WLED_SERVICE = "_wled._tcp.local"
WLED_LISTEN = 1.5   # seconds to wait for answers
WLED_PROTOS = {5568: "sacn", 6454: "artnet", 4048: "ddp"}
# WLED's DMX modes that give each LED its own channels: channels per LED, and LEDs per universe after the first
WLED_PIXEL_MODES = {4: (3, 170), 5: (3, 170), 6: (4, 128)}   # Multi RGB, Dimmer + Multi RGB, Multi RGBW


def mdns_query(name, qtype=12):
    labels = b"".join(bytes([len(p)]) + p.encode("ascii") for p in name.split(".") if p)
    return struct.pack(">HHHHHH", 0x4E50, 0, 1, 0, 0, 0) + labels + b"\x00" + struct.pack(">HH", qtype, 1)


def dns_name(d, i, depth=0):
    """A name at offset i, following compression pointers; returns it and the offset after it."""
    parts, end = [], None
    while i < len(d):
        n = d[i]
        if n == 0:
            i += 1
            break
        if n & 0xC0 == 0xC0:
            if i + 1 >= len(d) or depth > 10:
                raise ValueError("bad name")
            if end is None:
                end = i + 2
            i, depth = ((n & 0x3F) << 8) | d[i + 1], depth + 1
            continue
        parts.append(d[i + 1:i + 1 + n].decode("utf-8", "replace"))
        i += 1 + n
    return ".".join(parts).lower(), (end if end is not None else i)


def parse_mdns(d):
    """The records of an mDNS answer: PTR name -> instances, SRV instance -> (host, port), A host -> address."""
    out = {"ptr": {}, "srv": {}, "a": {}}
    if len(d) < 12:
        return out
    qd, an, ns, ar = struct.unpack(">HHHH", d[4:12])
    i = 12
    try:
        for _ in range(qd):
            _, i = dns_name(d, i)
            i += 4
        for _ in range(an + ns + ar):
            name, i = dns_name(d, i)
            rtype, _, _, rdlen = struct.unpack(">HHIH", d[i:i + 10])
            i += 10
            rd = i
            if rtype == 12:
                out["ptr"].setdefault(name, []).append(dns_name(d, rd)[0])
            elif rtype == 33 and rdlen >= 6:
                port = struct.unpack(">H", d[rd + 4:rd + 6])[0]
                out["srv"][name] = (dns_name(d, rd + 6)[0], port)
            elif rtype == 1 and rdlen == 4:
                out["a"][name] = socket.inet_ntoa(d[rd:rd + 4])
            i = rd + rdlen
    except (ValueError, struct.error, IndexError, OSError):
        pass
    return out


def wled_node(ip, info, cfg):
    """A WLED's settings as a node, like an ArtPoll reply: its universes as JGPix counts them (from 0, sACN's one
    lower), and what the page needs to make a controller of it (LED count, channels per LED, start address)."""
    live = ((cfg.get("if") or {}).get("live") or {}) if isinstance(cfg, dict) else {}
    dmx = live.get("dmx") or {}
    port = int(live.get("port") or 5568)
    proto = WLED_PROTOS.get(port, "sacn" if port == 5568 else "artnet")
    leds = int(((info.get("leds") or {}).get("count")) or 0)
    uni, addr, mode = int(dmx.get("uni") or 1), int(dmx.get("addr") or 1), int(dmx.get("mode") if dmx.get("mode") is not None else 4)
    first = uni - 1 if proto == "sacn" else uni   # nouPix counts universes from 0 as Art-Net does
    cpl, per = WLED_PIXEL_MODES.get(mode, (3, 170))
    if proto == "ddp":   # DDP says what the pixels are itself: WLED's DMX mode doesn't apply, its LEDs do
        cpl, per, mode, addr = (4 if (info.get("leds") or {}).get("rgbw") else 3), 0, 4, 1
    if mode == 5:
        addr += 1   # the dimmer takes the first channel
    in_first = max(0, (513 - addr) // cpl)
    count = 1 + (max(0, leds - in_first) + per - 1) // per if leds and per else 1
    notes = []
    if not live.get("en", True):
        notes.append("Receiving is off in WLED (Sync Interfaces, Realtime: Receive UDP realtime).")
    if proto == "ddp":
        pass
    elif mode not in WLED_PIXEL_MODES:
        notes.append("Its DMX mode isn't Multi RGB or RGBW: one color for all, or effects.")
    elif mode == 5:
        notes.append("Dimmer + Multi RGB: the first channel is WLED's dimmer.")
    led_text = "%d LED%s, %s" % (leds, "" if leds == 1 else "s", "RGBW" if cpl == 4 else "RGB")
    where = "DDP" if proto == "ddp" else "%s universe %d from channel %d" % ({"sacn": "sACN", "artnet": "Art-Net"}[proto], uni, int(dmx.get("addr") or 1))
    return {
        "ip": ip, "from": ip, "shortName": str(info.get("name") or "WLED")[:40], "longName": "WLED " + str(info.get("ver") or ""),
        "report": " ".join([led_text + ", " + where + "."] + notes), "ports": 1,
        "outUniverses": [first + k for k in range(count)] if proto != "ddp" else [],
        "mac": ":".join(re.findall("..", str(info.get("mac") or "").lower())) if info.get("mac") else "",
        "bindIndex": -1, "sacn": proto == "sacn", "canSwitch": True, "seen": time.time(),
        "wled": {"proto": proto, "leds": leds, "chPx": cpl, "universe": first, "address": addr, "mode": mode,
                 "multicast": bool(live.get("mc")), "receiving": bool(live.get("en", True)), "pixels": mode in WLED_PIXEL_MODES},
    }


class WledFinder:
    """Asks mDNS for WLEDs on the chosen networks, reads each one's settings, and reports it as a node."""

    def __init__(self, found):
        self.found = found   # called with each node
        self.busy = False
        self.again = None    # a Discover during a search: searched once more when it ends (settings may have changed)
        self.lock = threading.Lock()

    def find(self, iface_ips):
        with self.lock:
            if self.busy:
                self.again = list(iface_ips)
                return
            self.busy = True
        threading.Thread(target=self._run, args=(list(iface_ips),), daemon=True).start()

    def _run(self, iface_ips):
        while iface_ips is not None:
            try:
                self._find(iface_ips)
            except Exception:
                pass
            with self.lock:
                iface_ips, self.again = self.again, None
                if iface_ips is None:
                    self.busy = False

    def _find(self, iface_ips):
        target = MDNS_GROUP
        if os.environ.get("NOUPIX_MDNS"):
            h, _, p = os.environ["NOUPIX_MDNS"].rpartition(":")
            target = (h, int(p))
        socks = []
        for ip in iface_ips or [""]:
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.bind((ip, 0))
                s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
                if ip:
                    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(ip))
                s.settimeout(0.1)
                s.sendto(mdns_query(WLED_SERVICE), target)
                socks.append(s)
            except OSError:
                pass
        seen, end = set(), time.time() + WLED_LISTEN
        while socks and time.time() < end:
            for s in socks:
                try:
                    data, addr = s.recvfrom(4096)
                except (socket.timeout, OSError):
                    continue
                rec = parse_mdns(data)
                for inst in rec["ptr"].get(WLED_SERVICE, []):
                    host, port = rec["srv"].get(inst, ("", 80))
                    ip = rec["a"].get(host) or addr[0]
                    if (ip, port) not in seen:
                        seen.add((ip, port))
                        threading.Thread(target=self._read, args=(ip, port), daemon=True).start()
        for s in socks:
            s.close()

    def _read(self, ip, port):
        def get(path):
            c = http.client.HTTPConnection(ip, port, timeout=2.5)
            try:
                c.request("GET", path)
                r = c.getresponse()
                return json.loads(r.read(200000).decode("utf-8", "replace")) if r.status == 200 else {}
            finally:
                c.close()
        try:
            info = get("/json/info")
            if not isinstance(info, dict) or not info:
                return
            cfg = get("/json/cfg")
            self.found(wled_node(ip, info, cfg if isinstance(cfg, dict) else {}))
        except (OSError, ValueError, http.client.HTTPException):
            pass


# --------------------------------------------------------------------------- WebSocket

def unmask(data, mask):
    n = len(data)
    m = (mask * (n // 4 + 1))[:n]
    return (int.from_bytes(data, "little") ^ int.from_bytes(m, "little")).to_bytes(n, "little")


class WebSocket:
    def __init__(self, rfile, wfile, sock=None):
        self.r, self.w, self.sock = rfile, wfile, sock
        self.lock = threading.Lock()
        self.alive = True
        self.heard = time.monotonic()   # when the other end last sent anything (a pong too)

    def _read(self, n):
        b = self.r.read(n)
        if not b or len(b) < n:
            raise ConnectionError("closed")
        self.heard = time.monotonic()
        return b

    def drop(self):
        """Ends the connection from here: for the other end gone though its close never came (a firewall on Windows,
        Avast's, can lose it). The reader stops waiting, and the window is let go (its Art-Net among it)."""
        self.alive = False
        if self.sock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def recv(self):
        op0, buf = None, b""
        while True:
            b0, b1 = self._read(2)
            fin, op, n = b0 & 0x80, b0 & 0x0F, b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            if n > 32 * 1024 * 1024:
                raise ConnectionError("frame too large")
            mask = self._read(4) if b1 & 0x80 else None
            data = self._read(n) if n else b""
            if mask:
                data = unmask(data, mask)
            if op == 8:
                raise ConnectionError("closed by client")
            if op == 9:
                self.send(data, 0xA)
                continue
            if op == 0xA:
                continue
            if op:
                op0, buf = op, data
            else:
                buf += data
            if fin:
                return op0, buf

    def send(self, data, op=1):
        if isinstance(data, str):
            data = data.encode("utf-8")
        n = len(data)
        if n < 126:
            hdr = bytes((0x80 | op, n))
        elif n < 65536:
            hdr = bytes((0x80 | op, 126)) + struct.pack(">H", n)
        else:
            hdr = bytes((0x80 | op, 127)) + struct.pack(">Q", n)
        with self.lock:
            if not self.alive:
                return
            try:
                self.w.write(hdr + data)
            except OSError:
                self.drop()

    def send_json(self, obj):
        self.send(json.dumps(obj))


# --------------------------------------------------------------------------- video from the network (NDI, OMT)
# A browser can't receive NDI or OMT, so the bridge does: it loads the library the user has installed (NDI Tools or the
# NDI runtime; libomt for Open Media Transport; nothing is bundled) with ctypes, lists the sources on the network and
# receives the ones a window plays.
# The window asks with {"t": "vin", "op": "find"} and {"t": "vin", "op": "sub", "subs": [{"proto", "name", "hq"}]};
# each stream has a thread that keeps its newest frame, and each window a thread that sends them as binary messages:
#   b"VIN1" | key length (1 byte) | key (utf-8) | width, height (2 bytes each, big-endian) | RGBA pixels, row by row
# A frame goes only once the one before it has gone out, so a slow page gets fewer frames, never a queue. Pixel
# mapping needs few pixels: by default the source's small preview stream (about 640 wide), and every frame is cut
# down to VIN_MAX_W (or VIN_MAX_W_HQ for full quality) by taking every n-th pixel.

VIN_MAX_W, VIN_MAX_W_HQ = 640, 1920
VIN_MAGIC = b"VIN1"


def ndi_library_paths():
    """Where the NDI library may be, most likely first."""
    env = os.environ.get("NOUPIX_NDI_LIB")
    paths = [env] if env else []
    if os.name == "nt":
        for v in ("NDI_RUNTIME_DIR_V6", "NDI_RUNTIME_DIR_V5", "NDI_RUNTIME_DIR_V4"):
            if os.environ.get(v):
                paths.append(os.path.join(os.environ[v], "Processing.NDI.Lib.x64.dll"))
        for d in (r"C:\Program Files\NDI\NDI 6 Runtime\v6", r"C:\Program Files\NDI\NDI 5 Runtime\v5",
                  r"C:\Program Files\NDI\NDI 6 Tools\Runtime", r"C:\Program Files\NDI\NDI 5 Tools\Runtime"):
            paths.append(os.path.join(d, "Processing.NDI.Lib.x64.dll"))
        paths.append("Processing.NDI.Lib.x64.dll")
    elif sys.platform == "darwin":
        for v in ("NDI_RUNTIME_DIR_V6", "NDI_RUNTIME_DIR_V5"):
            if os.environ.get(v):
                paths.append(os.path.join(os.environ[v], "libndi.dylib"))
        paths += ["/usr/local/lib/libndi.dylib", "/opt/homebrew/lib/libndi.dylib",
                  "/Library/NDI SDK for Apple/lib/macOS/libndi.dylib", "/Library/NDI 6 SDK for Apple/lib/macOS/libndi.dylib",
                  "/Applications/NDI Video Monitor.app/Contents/Frameworks/libndi.dylib", "libndi.dylib"]
    else:
        for d in ("", "/usr/lib/", "/usr/local/lib/", "/usr/lib/x86_64-linux-gnu/", "/usr/lib/aarch64-linux-gnu/"):
            paths += [d + "libndi.so.6", d + "libndi.so.5", d + "libndi.so"]
    return paths


class Ndi:
    """The parts of the NDI library JGPix uses: finding sources and receiving video as RGBA."""
    proto = "ndi"

    def __init__(self, path=None):
        self.lib, self.note, self.finder, self.urls = None, "", None, {}
        self.lock = threading.Lock()
        try:
            import ctypes
        except ImportError:
            self.note = "This Python can't load libraries."
            return
        self.C = ctypes
        lib = None
        for p in ([path] if path else ndi_library_paths()):
            try:
                lib = ctypes.CDLL(p)
                self.path = p
                break
            except OSError:
                continue
        if lib is None:
            self.note = "NDI isn't installed on this computer. Install NDI Tools (free, from ndi.video) and restart JGPix."
            return
        C = ctypes

        class Source(C.Structure):
            _fields_ = [("p_ndi_name", C.c_char_p), ("p_url_address", C.c_char_p)]

        class FindCreate(C.Structure):
            _fields_ = [("show_local_sources", C.c_bool), ("p_groups", C.c_char_p), ("p_extra_ips", C.c_char_p)]

        class RecvCreate(C.Structure):
            _fields_ = [("source_to_connect_to", Source), ("color_format", C.c_int), ("bandwidth", C.c_int),
                        ("allow_video_fields", C.c_bool), ("p_ndi_recv_name", C.c_char_p)]

        class VideoFrame(C.Structure):
            _fields_ = [("xres", C.c_int), ("yres", C.c_int), ("FourCC", C.c_uint32), ("frame_rate_N", C.c_int),
                        ("frame_rate_D", C.c_int), ("picture_aspect_ratio", C.c_float), ("frame_format_type", C.c_int),
                        ("timecode", C.c_int64), ("p_data", C.c_void_p), ("line_stride_in_bytes", C.c_int),
                        ("p_metadata", C.c_char_p), ("timestamp", C.c_int64)]
        self.Source, self.FindCreate, self.RecvCreate, self.VideoFrame = Source, FindCreate, RecvCreate, VideoFrame
        try:
            sig = {
                "NDIlib_initialize": (C.c_bool, []),
                "NDIlib_find_create_v2": (C.c_void_p, [C.POINTER(FindCreate)]),
                "NDIlib_find_get_current_sources": (C.POINTER(Source), [C.c_void_p, C.POINTER(C.c_uint32)]),
                "NDIlib_recv_create_v3": (C.c_void_p, [C.POINTER(RecvCreate)]),
                "NDIlib_recv_destroy": (None, [C.c_void_p]),
                "NDIlib_recv_capture_v2": (C.c_int, [C.c_void_p, C.POINTER(VideoFrame), C.c_void_p, C.c_void_p, C.c_uint32]),
                "NDIlib_recv_free_video_v2": (None, [C.c_void_p, C.POINTER(VideoFrame)]),
            }
            for name, (res, args) in sig.items():
                f = getattr(lib, name)
                f.restype, f.argtypes = res, args
        except AttributeError:
            self.note = "The NDI library found is too old. Install NDI Tools 5 or newer."
            return
        if not lib.NDIlib_initialize():
            self.note = "NDI can't run on this computer's processor."
            return
        self.lib = lib

    def sources(self):
        """The names of the NDI sources seen on the network so far."""
        if not self.lib:
            return []
        C = self.C
        with self.lock:
            if not self.finder:
                # NOUPIX_NDI_EXTRA_IPS: computers to ask directly, where the network doesn't pass NDI's discovery
                extra = os.environ.get("NOUPIX_NDI_EXTRA_IPS")
                fc = self.FindCreate(True, None, extra.encode() if extra else None)
                self.finder = self.lib.NDIlib_find_create_v2(C.byref(fc))
                if not self.finder:
                    return []
            n = C.c_uint32(0)
            arr = self.lib.NDIlib_find_get_current_sources(self.finder, C.byref(n))
            # a receiver connects sooner with the source's address than by its name alone
            for i in range(n.value):
                if arr[i].p_ndi_name:
                    self.urls[arr[i].p_ndi_name.decode("utf-8", "replace")] = arr[i].p_url_address
            return sorted({arr[i].p_ndi_name.decode("utf-8", "replace") for i in range(n.value) if arr[i].p_ndi_name})

    def open(self, name, hq):
        """A receiver for one source, or None."""
        if not self.lib:
            return None
        C = self.C
        end = time.monotonic() + 3.0
        while name not in self.urls and time.monotonic() < end:   # a source just asked for: wait a moment to find where it is
            self.sources()
            if name not in self.urls:
                time.sleep(0.25)
        rc = self.RecvCreate(self.Source(name.encode("utf-8"), self.urls.get(name)), 2, 100 if hq else 0, False, b"JGPix")   # RGBX_RGBA; highest or lowest
        r = self.lib.NDIlib_recv_create_v3(C.byref(rc))
        return NdiReceiver(self, r) if r else None


class NdiReceiver:
    def __init__(self, ndi, r):
        self.ndi, self.r = ndi, r

    def capture(self, timeout_ms):
        """The next video frame as (width, height, stride, RGBA bytes), or None."""
        n, C = self.ndi, self.ndi.C
        vf = n.VideoFrame()
        if n.lib.NDIlib_recv_capture_v2(self.r, C.byref(vf), None, None, timeout_ms) != 1:   # 1: a video frame
            return None
        try:
            if not vf.p_data or vf.xres <= 0 or vf.yres <= 0:
                return None
            stride = vf.line_stride_in_bytes or vf.xres * 4
            return vf.xres, vf.yres, stride, C.string_at(vf.p_data, stride * vf.yres)
        finally:
            n.lib.NDIlib_recv_free_video_v2(self.r, C.byref(vf))

    def close(self):
        if self.r:
            self.ndi.lib.NDIlib_recv_destroy(self.r)
            self.r = None


def omt_library_paths():
    """Where the OMT library (libomt, with libvmx beside it) may be, most likely first."""
    env = os.environ.get("NOUPIX_OMT_LIB")
    paths = [env] if env else []
    name = "libomt.dll" if os.name == "nt" else "libomt.dylib" if sys.platform == "darwin" else "libomt.so"
    for d in (HERE, os.path.join(HERE, "omt"), os.path.join(os.path.expanduser("~"), ".noupix", "omt")):
        paths.append(os.path.join(d, name))
    if sys.platform == "darwin":
        paths += ["/usr/local/lib/libomt.dylib", "/opt/homebrew/lib/libomt.dylib"]
    elif os.name != "nt":
        paths += ["/usr/local/lib/libomt.so", "/usr/lib/libomt.so"]
    return paths + [name]


class Omt:
    """The parts of libomt (Open Media Transport) JGPix uses: finding sources and receiving video as BGRA."""
    proto, bgra = "omt", True

    def __init__(self, path=None):
        self.lib, self.note = None, ""
        self.lock = threading.Lock()
        import ctypes as C
        self.C = C
        lib = None
        for p in ([path] if path else omt_library_paths()):
            try:
                lib = C.CDLL(p)
                break
            except OSError:
                continue
        if lib is None:
            self.note = ("OMT isn't installed for JGPix. Put libomt and libvmx (from the Open Media Transport releases) "
                         "in the folder ~/.noupix/omt and restart JGPix.")
            return

        class MediaFrame(C.Structure):   # OMTMediaFrame in libomt.h
            _fields_ = [("Type", C.c_int), ("Timestamp", C.c_int64), ("Codec", C.c_int), ("Width", C.c_int), ("Height", C.c_int),
                        ("Stride", C.c_int), ("Flags", C.c_int), ("FrameRateN", C.c_int), ("FrameRateD", C.c_int),
                        ("AspectRatio", C.c_float), ("ColorSpace", C.c_int), ("SampleRate", C.c_int), ("Channels", C.c_int),
                        ("SamplesPerChannel", C.c_int), ("Data", C.c_void_p), ("DataLength", C.c_int),
                        ("CompressedData", C.c_void_p), ("CompressedLength", C.c_int),
                        ("FrameMetadata", C.c_void_p), ("FrameMetadataLength", C.c_int)]
        self.MediaFrame = MediaFrame
        try:
            sig = {
                "omt_discovery_getaddresses": (C.POINTER(C.c_char_p), [C.POINTER(C.c_int)]),
                "omt_receive_create": (C.c_void_p, [C.c_char_p, C.c_int, C.c_int, C.c_int]),
                "omt_receive_destroy": (None, [C.c_void_p]),
                "omt_receive": (C.POINTER(MediaFrame), [C.c_void_p, C.c_int, C.c_int]),
            }
            for name, (res, args) in sig.items():
                f = getattr(lib, name)
                f.restype, f.argtypes = res, args
        except AttributeError:
            self.note = "The OMT library found isn't one JGPix can use."
            return
        self.lib = lib

    def sources(self):
        if not self.lib:
            return []
        C = self.C
        with self.lock:
            n = C.c_int(0)
            arr = self.lib.omt_discovery_getaddresses(C.byref(n))
            return sorted({arr[i].decode("utf-8", "replace") for i in range(max(0, n.value)) if arr and arr[i]})

    def open(self, name, hq):
        if not self.lib:
            return None
        # video only, BGRA, the 1/8 preview unless full quality is asked for
        r = self.lib.omt_receive_create(name.encode("utf-8"), 2, 2, 0 if hq else 1)
        return OmtReceiver(self, r) if r else None


class OmtReceiver:
    def __init__(self, omt, r):
        self.omt, self.r = omt, r

    def capture(self, timeout_ms):
        """The next video frame as (width, height, stride, BGRA bytes), or None. The data is libomt's until the next call."""
        lib, C = self.omt.lib, self.omt.C
        p = lib.omt_receive(self.r, 2, timeout_ms)
        if not p:
            return None
        f = p.contents
        if f.Type != 2 or not f.Data or f.Width <= 0 or f.Height <= 0 or f.Codec not in (0x41524742, 0x58524742):   # BGRA, BGRX
            return None
        stride = f.Stride or f.Width * 4
        return f.Width, f.Height, stride, C.string_at(f.Data, stride * f.Height)

    def close(self):
        if self.r:
            self.omt.lib.omt_receive_destroy(self.r)
            self.r = None


def bgra_to_rgba(data):
    b = bytearray(data)
    b[0::4], b[2::4] = data[2::4], data[0::4]
    return bytes(b)


# --------------------------------------------------------------------------- OMT in its own process
# libomt is .NET compiled to native code: when its runtime can't start, or meets an error it doesn't catch, it ends the
# whole process (abort). So the bridge never loads it: a helper process does (this program again, with --omt-helper),
# and the bridge talks to it through its input and output. If the helper dies, the bridge says why (the last lines it
# wrote) and goes on, with NDI and everything else; the next time a window asks, a new helper is tried.
#   to the helper: one JSON object a line: {op: 'find'} | {op: 'open', rid, name, hq} | {op: 'close', rid}
#   from it: length (4 bytes) | 'J' and a JSON object (its note when it starts, the sources found, whether a receiver
#   opened) or 'F' | rid, width, height (4 bytes each) | RGBA pixels, already cut down to size

def omt_helper_command(path):
    me = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, os.path.abspath(__file__)]
    return me + ["--omt-helper"] + (["--omt-lib", path] if path else [])


class OmtProcess:
    """The bridge's side of OMT: the same parts as Omt (sources, open), with libomt in the helper process."""
    proto, bgra = "omt", False
    RETRY = 10.0   # seconds before a helper that died is started again
    name = "OMT"

    def __init__(self, path=None):
        self.path, self.lock, self.p, self.died_at = path, threading.RLock(), None, 0.0
        self.lib, self.note, self.rx, self.replies, self.rid = None, "", {}, {}, 0
        self.tail = []   # the last lines the helper wrote to its error output
        self.changed = threading.Condition(self.lock)
        self._start()

    def command(self):
        return omt_helper_command(self.path)

    def _start(self):
        try:
            p = subprocess.Popen(self.command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            self.lib, self.note = None, "%s's helper couldn't start: %s" % (self.name, e)
            return
        self.p, self.tail = p, []
        threading.Thread(target=self._errors, args=(p,), daemon=True).start()
        threading.Thread(target=self._read, args=(p,), daemon=True).start()
        first = self._reply(p, "hello", 15.0)
        if first is None:
            return
        self.lib, self.note = (True if first.get("ok") else None), first.get("note", "")

    def _errors(self, p):
        for line in p.stderr:
            line = line.decode("utf-8", "replace").rstrip()
            if line:
                self.tail = (self.tail + [line])[-12:]

    def _read(self, p):
        out = p.stdout
        try:
            while True:
                head = out.read(4)
                if len(head) < 4:
                    break
                body = out.read(struct.unpack(">I", head)[0])
                if body[:1] == b"F":
                    rid, w, h = struct.unpack(">III", body[1:13])
                    r = self.rx.get(rid)
                    if r:
                        with self.changed:
                            r.frame, r.seq = (w, h, w * 4, body[13:]), r.seq + 1
                            self.changed.notify_all()
                elif body[:1] == b"J":
                    m = json.loads(body[1:].decode("utf-8"))
                    with self.changed:
                        self.replies[m.get("re", "")] = m
                        self.changed.notify_all()
        except (OSError, ValueError):
            pass
        p.wait()
        time.sleep(0.2)   # its last words, from the error output
        with self.changed:
            if self.p is p:
                self.p, self.lib, self.died_at = None, None, time.monotonic()
                said = [l for l in self.tail if l.strip()][-3:]
                self.note = ("%s's library stopped (exit code %s)%s. JGPix goes on without it, and tries again in a few seconds."
                             % (self.name, p.returncode, ": " + " / ".join(said)[:400] if said else ""))
                log(self.note)
            self.changed.notify_all()

    def _send(self, msg):
        p = self.p
        if not p:
            return False
        try:
            p.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
            p.stdin.flush()
            return True
        except (OSError, ValueError):
            return False

    def _reply(self, p, re_, timeout):
        end = time.monotonic() + timeout
        with self.changed:
            while re_ not in self.replies and self.p is p and time.monotonic() < end:
                self.changed.wait(max(0.0, end - time.monotonic()))
            return self.replies.pop(re_, None)

    def _alive(self):
        with self.lock:
            if self.p is None and time.monotonic() - self.died_at > self.RETRY:
                self._start()
            return self.p if self.lib else None

    @staticmethod
    def quality(hq):
        return bool(hq)

    def sources(self):
        p = self._alive()
        if not p or not self._send({"op": "find"}):
            return []
        m = self._reply(p, "find", 5.0)
        return [n for n in (m or {}).get("sources", []) if isinstance(n, str)]

    def open(self, name, hq):
        p = self._alive()
        if not p:
            return None
        with self.lock:
            self.rid += 1
            rid = self.rid
            r = self.rx[rid] = OmtProcessReceiver(self, p, rid)
        m = self._send({"op": "open", "rid": rid, "name": name, "hq": self.quality(hq)}) and self._reply(p, "open%d" % rid, 10.0)
        if not (m and m.get("ok")):
            r.close()
            return None
        return r


class ShareProcess(OmtProcess):
    """Syphon (Mac) or Spout (Windows): pictures other programs on this computer share on the graphics card, received
    by a helper process too (sharedvideo.py), so a graphics driver that fails never takes the bridge with it."""
    proto, name = sharedvideo.PROTO, sharedvideo.LABEL.get(sharedvideo.PROTO, "")

    def command(self):
        return omt_helper_command(None)[:-1] + ["--share-helper"]

    @staticmethod
    def quality(hq):   # Light, 720p or 1080p
        return int(hq)


class OmtProcessReceiver:
    def __init__(self, omt, p, rid):
        self.omt, self.p, self.rid, self.frame, self.seq, self.taken = omt, p, rid, None, 0, 0

    def capture(self, timeout_ms):
        o = self.omt
        end = time.monotonic() + timeout_ms / 1000.0
        with o.changed:
            while self.seq == self.taken and o.p is self.p and time.monotonic() < end:
                o.changed.wait(max(0.0, end - time.monotonic()))
            if self.seq == self.taken:
                return None
            self.taken = self.seq
            return self.frame

    def close(self):
        o = self.omt
        if o.rx.pop(self.rid, None) and o.p is self.p:
            o._send({"op": "close", "rid": self.rid})


def omt_helper(path):
    """The helper process: loads libomt, and answers the bridge (see OmtProcess)."""
    out = os.fdopen(os.dup(1), "wb")   # the answers; whatever else writes to the output goes to the error output
    os.dup2(2, 1)
    wlock = threading.Lock()

    def put(kind, body):
        with wlock:
            out.write(struct.pack(">I", len(body) + 1) + kind + body)
            out.flush()

    def say(m):
        put(b"J", json.dumps(m).encode("utf-8"))

    omt = Omt(path)
    say({"re": "hello", "ok": bool(omt.lib), "note": omt.note})
    rxs = {}

    def receive(rid, rx, hq):
        while rid in rxs:
            f = rx.capture(250)
            if f is None:
                continue
            w, h, data = shrink_rgba(*f, VIN_MAX_W_HQ if hq else VIN_MAX_W)
            put(b"F", struct.pack(">III", rid, w, h) + bgra_to_rgba(data))
        rx.close()

    for line in sys.stdin.buffer:
        try:
            m = json.loads(line.decode("utf-8"))
        except ValueError:
            continue
        op = m.get("op")
        if op == "find":
            say({"re": "find", "sources": omt.sources() if omt.lib else []})
        elif op == "open":
            rid = int(m.get("rid", 0))
            rx = omt.open(str(m.get("name", "")), m.get("hq") is True) if omt.lib else None
            if rx:
                rxs[rid] = True
                threading.Thread(target=receive, args=(rid, rx, m.get("hq") is True), daemon=True).start()
            say({"re": "open%d" % rid, "ok": bool(rx)})
        elif op == "close":
            rxs.pop(int(m.get("rid", 0)), None)
    # the bridge has gone: stop at once
    os._exit(0)


def shrink_rgba(w, h, stride, data, max_w):
    """Takes every n-th pixel of every n-th row, so the frame is at most max_w wide, the rows packed tightly."""
    import array
    k = -(-w // max_w)
    if k == 1 and stride == w * 4:
        return w, h, data
    if stride % 4:
        data, stride = b"".join(data[y * stride:y * stride + w * 4] for y in range(h)), w * 4
    px, out, W = array.array("I"), array.array("I"), stride // 4
    px.frombytes(data[:W * 4 * h])
    for y in range(0, h, k):
        out.extend(px[y * W:y * W + w:k])
    return len(range(0, w, k)), len(range(0, h, k)), out.tobytes()


class Stream:
    """One source being received: a thread that keeps its newest frame."""

    def __init__(self, backend, key, name, hq):
        self.backend, self.key, self.name, self.hq = backend, key, name, hq
        self.frame, self.seq, self.state, self.size = None, 0, "connecting", None
        self.frames, self.users, self.alive = 0, 0, True
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        rx, last = None, time.monotonic()
        while self.alive:
            if rx is None:
                rx = self.backend.open(self.name, self.hq)
                if rx is None:
                    self.state = "error"
                    time.sleep(1.0)
                    continue
            f = rx.capture(250)
            now = time.monotonic()
            if f is None:
                if now - last > 2.0:
                    self.state = "waiting"
                if now - last > 6.0:   # connect again: the source may have moved, or been found only now
                    rx.close()
                    rx, last = None, now
                    getattr(self.backend, "urls", {}).pop(self.name, None)
                continue
            w, h, data = shrink_rgba(*f, VIN_MAX_W_HQ if self.hq else VIN_MAX_W)
            if getattr(self.backend, "bgra", False):
                data = bgra_to_rgba(data)
            last, self.state, self.size = now, "ok", (w, h)
            with VIN_CHANGED:
                self.frame, self.seq, self.frames = (w, h, data), self.seq + 1, self.frames + 1
                VIN_CHANGED.notify_all()
        if rx:
            rx.close()


VIN_CHANGED = threading.Condition()


class VideoIn:
    """The streams the windows play, shared between them."""

    def __init__(self, ndi_path=None, omt_path=None):
        self.ndi_path, self.omt_path, self._backends, self._share = ndi_path, omt_path, None, None
        self.streams, self.lock = {}, threading.RLock()

    @property
    def backends(self):
        # loaded when a window first asks, so starting nouPix never waits for them
        with self.lock:
            if self._backends is None:
                self._backends = {"ndi": Ndi(self.ndi_path), "omt": OmtProcess(self.omt_path)}
            return self._backends

    def share(self):
        """Syphon or Spout, its helper started when a window first asks for it; None on a computer with neither."""
        with self.lock:
            if self._share is None and ShareProcess.proto:
                self._share = ShareProcess()
            return self._share

    def asked(self, proto):
        """The ones a window asks about: Syphon's or Spout's, or the network's (NDI and OMT)."""
        if proto in sharedvideo.LABEL:
            return {proto: self.share()} if proto == ShareProcess.proto else {}
        return self.backends

    def info(self, proto=None):
        return {p: {"ok": bool(b.lib), "note": b.note} for p, b in self.asked(proto).items()}

    def find(self, proto=None):
        out = []
        for p, b in self.asked(proto).items():
            out += [{"proto": p, "name": n} for n in b.sources()]
        return out

    def window(self, ws):
        """Called once per window: returns the function its messages go to, and the one to call when it closes."""
        subs = {}   # key -> [stream, last seq sent]

        def message(msg):
            if msg.get("op") == "find":
                proto = msg.get("proto") if isinstance(msg.get("proto"), str) else None
                ws.send_json({"t": "vin", "sources": self.find(proto), "info": self.info(proto)})
            elif msg.get("op") == "sub" and isinstance(msg.get("subs"), list):
                want = {}
                for s in msg["subs"][:16]:
                    if isinstance(s, dict) and isinstance(s.get("proto"), str) and s["proto"] in self.asked(s["proto"]) and isinstance(s.get("name"), str) and s["name"]:
                        name, hq = s["name"][:120], s.get("hq") is True
                        if s["proto"] == ShareProcess.proto:
                            hq = s["hq"] if s.get("hq") in (1, 2) else 0
                        want["%s|%s|%d" % (s["proto"], name, hq)] = (s["proto"], name, hq)
                with self.lock:
                    for key in [k for k in subs if k not in want]:
                        self._release(subs.pop(key)[0])
                    for key, (p, name, hq) in want.items():
                        if key not in subs:
                            st = self.streams.get(key)
                            if not st:
                                st = self.streams[key] = Stream(self.asked(p)[p], key, name, hq)
                            st.users += 1
                            subs[key] = [st, 0]
                with VIN_CHANGED:
                    VIN_CHANGED.notify_all()

        def send_loop():
            last_status = 0.0
            while ws.alive:
                with VIN_CHANGED:
                    VIN_CHANGED.wait(0.5)
                with self.lock:
                    items = list(subs.items())
                for key, s in items:
                    st = s[0]
                    if st.seq != s[1] and st.frame:
                        s[1] = st.seq
                        w, h, data = st.frame
                        k = key.encode("utf-8")
                        ws.send(VIN_MAGIC + bytes((len(k),)) + k + struct.pack(">HH", w, h) + data, 2)
                now = time.monotonic()
                if items and now - last_status > 1.0:
                    last_status = now
                    ws.send_json({"t": "vin", "status": {key: {"state": s[0].state, "size": s[0].size} for key, s in items}})

        def closed():
            with self.lock:
                for s in subs.values():
                    self._release(s[0])
                subs.clear()
        threading.Thread(target=send_loop, daemon=True).start()
        return message, closed

    def _release(self, st):
        st.users -= 1
        if st.users <= 0:
            st.alive = False
            self.streams.pop(st.key, None)


# --------------------------------------------------------------------------- the project that opens at the start
# A computer that starts nouPix by itself (a show computer, a Raspberry Pi) opens the project chosen for it in Settings
# (Open this project when nouPix starts): the window sends it here, it is kept in STARTUP_FILE, and the first window
# after the bridge starts gets it. --project FILE opens that file instead, without changing the one kept.

STARTUP_FILE = os.environ.get("NOUPIX_STARTUP_FILE") or os.path.join(os.path.expanduser("~"), ".noupix", "startup.noupix")


class Startup:
    def __init__(self, path=None):
        self.lock = threading.Lock()
        self.kept = self._read(STARTUP_FILE)
        self.given = self._read(path) if path else None
        if path and self.given is None:
            log("Could not open %s as a JGPix project: starting without it." % path)

    @staticmethod
    def _read(fn):
        try:
            with open(fn, "r", encoding="utf-8") as f:
                p = json.load(f)
            return p if isinstance(p, dict) and isinstance(p.get("fixtures"), list) else None
        except (OSError, ValueError):
            return None

    def meta(self):
        p = self.kept
        return {"id": p.get("id"), "name": p.get("name")} if p else None

    def first(self):
        """The project the first window opens: the one given with --project, or the one kept."""
        return self.given or self.kept

    def message(self, msg):
        with self.lock:
            if msg.get("op") == "set" and isinstance(msg.get("project"), dict) and isinstance(msg["project"].get("fixtures"), list):
                self.kept = msg["project"]
                try:
                    os.makedirs(os.path.dirname(STARTUP_FILE), exist_ok=True)
                    tmp = STARTUP_FILE + ".tmp"
                    with open(tmp, "w", encoding="utf-8") as f:
                        json.dump(self.kept, f)
                    os.replace(tmp, STARTUP_FILE)
                except OSError as e:
                    log("Could not keep the startup project: %s" % e)
            elif msg.get("op") == "clear":
                self.kept = None
                try:
                    os.remove(STARTUP_FILE)
                except OSError:
                    pass


# --------------------------------------------------------------------------- media library and packages
# Images and videos added to a project are copied once into MEDIA_DIR, named by their content (the first 32 hex digits
# of their SHA-256, and their extension), and played from here (/media/<name>, with ranges, so a video can seek): a
# project refers to them by that name and finds them again in every session, without relinking. A package
# (name.noupixpkg) is a zip of the project (project.noupix) and the media it uses (media/<name>), stored as they are
# (videos are compressed already); opening one puts its media into this computer's library.

MEDIA_DIR = os.environ.get("NOUPIX_MEDIA_DIR") or os.path.join(os.path.expanduser("~"), ".noupix", "media")
MEDIA_NAME = re.compile(r"^[0-9a-f]{32}\.[a-z0-9]{1,5}$")
MEDIA_TYPES = {"mp4": "video/mp4", "m4v": "video/mp4", "mov": "video/quicktime", "webm": "video/webm", "mkv": "video/x-matroska",
               "ogv": "video/ogg", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif",
               "webp": "image/webp", "avif": "image/avif", "bmp": "image/bmp", "svg": "image/svg+xml",
               # a timeline's audio
               "mp3": "audio/mpeg", "wav": "audio/wav", "ogg": "audio/ogg", "oga": "audio/ogg", "opus": "audio/ogg",
               "m4a": "audio/mp4", "aac": "audio/aac", "flac": "audio/flac"}
PACKAGES = {}   # token -> (project text, media names, made at): a package asked for, then fetched by its link


def media_path(name):
    return os.path.join(MEDIA_DIR, name) if isinstance(name, str) and MEDIA_NAME.match(name) else None


def media_ext(filename):
    ext = os.path.splitext(filename or "")[1].lstrip(".").lower()
    return ext if ext in MEDIA_TYPES else None


def media_store(read, length, ext, chunk=1 << 20):
    """Copies length bytes from read() into the library; returns its name (the same content is kept once)."""
    os.makedirs(MEDIA_DIR, exist_ok=True)
    h = hashlib.sha256()
    tmp = os.path.join(MEDIA_DIR, ".in-%s" % secrets.token_hex(8))
    try:
        with open(tmp, "wb") as f:
            left = length
            while left > 0:
                b = read(min(chunk, left))
                if not b:
                    raise ConnectionError("the file stopped coming")
                h.update(b)
                f.write(b)
                left -= len(b)
        name = "%s.%s" % (h.hexdigest()[:32], ext)
        final = os.path.join(MEDIA_DIR, name)
        if os.path.exists(final):
            os.remove(tmp)
        else:
            os.replace(tmp, final)
        return name
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


class ChunkedWriter:
    """A response body written as HTTP/1.1 chunks (Transfer-Encoding: chunked), for a body whose size isn't known."""

    def __init__(self, out):
        self.out = out

    def write(self, b):
        n = memoryview(b).nbytes
        if n:
            self.out.write(b"%x\r\n" % n)
            self.out.write(b)
            self.out.write(b"\r\n")
        return n

    def flush(self):
        self.out.flush()

    def end(self):
        self.out.write(b"0\r\n\r\n")


class MediaHandler:
    """The local server's part for the library and packages (mixed into Handler)."""

    def media_get(self, name):
        fn = media_path(name)
        if not fn or not os.path.isfile(fn):
            return self.send_error(404, "Not in the media library")
        size = os.path.getsize(fn)
        start, end = 0, size - 1
        rng = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range", "").strip())
        if rng and (rng.group(1) or rng.group(2)):
            if rng.group(1):
                start = int(rng.group(1))
                end = min(int(rng.group(2)), size - 1) if rng.group(2) else size - 1
            else:   # the last n bytes
                start = max(0, size - int(rng.group(2)))
            if start >= size or start > end:
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % size)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(206)
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        else:
            self.send_response(200)
        self.send_header("Content-Type", MEDIA_TYPES.get(name.rsplit(".", 1)[1], "application/octet-stream"))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if self.command == "HEAD":
            return
        try:
            with open(fn, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    b = f.read(min(1 << 20, left))
                    if not b:
                        break
                    self.wfile.write(b)
                    left -= len(b)
        except (ConnectionError, OSError):
            self.close_connection = True

    def media_info(self, query):
        names = [n for n in urllib.parse.parse_qs(query).get("names", [""])[0].split(",") if n]
        out = {}
        for n in names[:2000]:
            fn = media_path(n)
            out[n] = os.path.getsize(fn) if fn and os.path.isfile(fn) else None
        total = 0
        try:
            for e in os.scandir(MEDIA_DIR):
                if MEDIA_NAME.match(e.name):
                    total += e.stat().st_size
        except OSError:
            pass
        self.reply_json(200, {"sizes": out, "library": total, "dir": MEDIA_DIR})

    def reply_json(self, status, obj):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def body_length(self):
        try:
            return max(0, int(self.headers.get("Content-Length", "0")))
        except ValueError:
            return 0

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        if not self.origin_ok():
            return self.send_error(403, "Origin not allowed")
        q = urllib.parse.parse_qs(u.query)
        n = self.body_length()
        if self.server.player and self.server.player_web.local_post(self, self.server.player, u.path, n):
            return
        if not self.server.player and recording.web_post(self, self.server.recorder, u.path, n):
            return
        try:
            if u.path == "/media":   # a file added to a project
                ext = media_ext(q.get("name", [""])[0])
                if not ext:
                    return self.reply_json(400, {"error": "not an image or video JGPix takes"})
                return self.reply_json(200, {"name": media_store(self.rfile.read, n, ext), "size": n})
            if u.path == "/media/clean":   # forget what isn't in the list kept
                keep = set(json.loads(self.rfile.read(n).decode("utf-8")).get("keep", []))
                freed = removed = 0
                for e in os.scandir(MEDIA_DIR) if os.path.isdir(MEDIA_DIR) else []:
                    if MEDIA_NAME.match(e.name) and e.name not in keep:
                        freed += e.stat().st_size
                        os.remove(e.path)
                        removed += 1
                return self.reply_json(200, {"removed": removed, "freed": freed})
            if u.path == "/package":   # the project for a package: its link comes back, to fetch it
                msg = json.loads(self.rfile.read(n).decode("utf-8"))
                media = [m for m in msg.get("media", []) if media_path(m) and os.path.isfile(media_path(m))]
                now = time.time()
                for t in [t for t, v in PACKAGES.items() if now - v[2] > 3600]:
                    PACKAGES.pop(t, None)
                token = secrets.token_urlsafe(12)
                PACKAGES[token] = (msg.get("project", ""), media, now)
                return self.reply_json(200, {"token": token})
            if u.path == "/package/open":   # a package opened: its media into the library, its project back
                return self.package_open(n)
            if u.path == "/save-path":   # Save in the app: the project written over the file it came from or went to
                msg = json.loads(self.rfile.read(n).decode("utf-8"))
                fn, text = msg.get("path", ""), msg.get("project", "")
                if (not isinstance(fn, str) or not isinstance(text, str) or not re.search(r"\.(noupix|json)$", fn, re.I)
                        or not os.path.isabs(fn) or not os.path.isdir(os.path.dirname(fn))):
                    return self.reply_json(400, {"error": "not a place for a JGPix project"})
                saved = json.loads(text)
                if not isinstance(saved, dict) or not isinstance(saved.get("fixtures"), list):
                    return self.reply_json(400, {"error": "not a JGPix project"})
                tmp = fn + ".saving"
                with open(tmp, "w", encoding="utf-8") as f:
                    f.write(text)
                os.replace(tmp, fn)   # whole or not at all: a project cut short never replaces the one there
                return self.reply_json(200, {"saved": fn})
            if u.path == "/open-path":   # a project or package by its path: one double-clicked, passed on by the app
                fn = json.loads(self.rfile.read(n).decode("utf-8")).get("path", "")
                if not isinstance(fn, str) or not re.search(r"\.(noupix|noupixpkg|json)$", fn, re.I) or not os.path.isfile(fn):
                    return self.reply_json(400, {"error": "not a JGPix project or package"})
                if fn.lower().endswith(".noupixpkg"):
                    return self.reply_json(200, self.package_read(fn))
                with open(fn, "r", encoding="utf-8") as f:
                    return self.reply_json(200, {"project": json.load(f), "media": []})
        except (ValueError, OSError, ConnectionError) as e:
            return self.reply_json(400, {"error": str(e)})
        self.send_error(404)

    def package_get(self, token):
        """The package as a stream: the zip is written as it goes, the videos read from the library."""
        import zipfile
        job = PACKAGES.pop(token, None)
        if not job:
            return self.send_error(404, "That package was already fetched, or is too old")
        text, media, _ = job
        # Its size isn't known before it is written: it goes in chunks, so its end is marked in the stream and the
        # connection stays open. A body that ends when the server closes the connection breaks where a firewall
        # turns that close into a reset (Avast's, on Windows), and a package cut short there would look complete.
        chunked = self.request_version != "HTTP/1.0"
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", "attachment")
        if chunked:
            self.send_header("Transfer-Encoding", "chunked")
        else:
            self.send_header("Connection", "close")
            self.close_connection = True
        self.send_header("X-Package-Size", str(sum(os.path.getsize(media_path(m)) for m in media) + len(text.encode("utf-8"))))
        self.end_headers()
        out = ChunkedWriter(self.wfile) if chunked else self.wfile
        try:
            with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
                z.writestr("project.noupix", text)
                for m in media:
                    with open(media_path(m), "rb") as src, z.open("media/" + m, "w", force_zip64=True) as dst:
                        shutil.copyfileobj(src, dst, 1 << 20)
            if chunked:
                out.end()
        except (ConnectionError, OSError):
            self.close_connection = True   # unfinished: without its last chunk the browser knows it is cut short

    @staticmethod
    def package_read(fn):
        """A package's media into the library; its project back, with the media's names."""
        import zipfile
        try:
            z = zipfile.ZipFile(fn)
        except zipfile.BadZipFile:
            raise ValueError("not a JGPix package")
        with z:
            names = z.namelist()
            if "project.noupix" not in names:
                raise ValueError("not a JGPix package (no project.noupix in it)")
            text = z.read("project.noupix").decode("utf-8")
            got = []
            for name in names:
                base = name[len("media/"):] if name.startswith("media/") else ""
                if not MEDIA_NAME.match(base):
                    continue
                with z.open(name) as src:
                    got.append(media_store(src.read, z.getinfo(name).file_size, base.rsplit(".", 1)[1]))
        return {"project": json.loads(text), "media": got}

    def package_open(self, n):
        import tempfile
        fd, tmp = tempfile.mkstemp(suffix=".noupixpkg")
        try:
            with os.fdopen(fd, "wb") as f:
                left = n
                while left > 0:
                    b = self.rfile.read(min(1 << 20, left))
                    if not b:
                        raise ConnectionError("the package stopped coming")
                    f.write(b)
                    left -= len(b)
            return self.reply_json(200, self.package_read(tmp))
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass


# --------------------------------------------------------------------------- HTTP handler

def platform_info():
    """This computer, for the page's update window: which download fits it (the app, on Windows or a Mac with Apple
    silicon or Intel), or, running from the source, how to bring that up to date (its folder, a git clone or not)."""
    if platform_info.known is None:
        osn = "windows" if sys.platform.startswith("win") else "mac" if sys.platform == "darwin" else "linux"
        arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
        if osn == "mac" and arch == "x64":
            # the Intel app on a Mac with Apple silicon (Rosetta) says x86_64: the Apple silicon download fits it
            try:
                out = subprocess.run(["sysctl", "-in", "sysctl.proc_translated"], capture_output=True, text=True, timeout=3).stdout
                if out.strip() == "1":
                    arch = "arm64"
            except (OSError, subprocess.SubprocessError):
                pass
        app = bool(getattr(sys, "frozen", False))
        here = os.path.dirname(os.path.abspath(__file__))
        platform_info.known = {"os": osn, "arch": arch, "app": app, **({} if app else {"dir": here, "git": os.path.exists(os.path.join(here, ".git"))})}
    return platform_info.known


platform_info.known = None


def local_ips():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    for probe in ("8.8.8.8", "10.255.255.254", "2.255.255.254", "192.168.255.254"):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((probe, 9))  # no packet is sent; this just asks the OS for a route
            ips.add(s.getsockname()[0])
        except OSError:
            pass
        finally:
            s.close()
    ips.discard("0.0.0.0")
    return sorted(ips, key=lambda ip: (ip.startswith("127."), ip))


IPV4 = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


def _posix_nets():
    """(name, ip, mask) of each IPv4 address on an interface that is up, from getifaddrs() (Linux, macOS)."""
    import ctypes
    import ctypes.util

    class sockaddr(ctypes.Structure):
        _fields_ = [("data", ctypes.c_ubyte * 16)]

    class ifaddrs(ctypes.Structure):
        pass
    ifaddrs._fields_ = [("ifa_next", ctypes.POINTER(ifaddrs)), ("ifa_name", ctypes.c_char_p), ("ifa_flags", ctypes.c_uint),
                        ("ifa_addr", ctypes.POINTER(sockaddr)), ("ifa_netmask", ctypes.POINTER(sockaddr))]
    libc = ctypes.CDLL(ctypes.util.find_library("c") or None)
    head = ctypes.POINTER(ifaddrs)()
    if libc.getifaddrs(ctypes.byref(head)) != 0:
        return []
    bsd = sys.platform == "darwin" or "bsd" in sys.platform   # their sockaddr starts with a length byte
    out = []
    try:
        cur = head
        while cur:
            a = cur.contents
            cur = a.ifa_next
            if not a.ifa_addr or not (a.ifa_flags & 1):   # IFF_UP
                continue
            d = bytes(a.ifa_addr.contents.data)
            if (d[1] if bsd else d[0] | d[1] << 8) != socket.AF_INET:
                continue
            m = bytes(a.ifa_netmask.contents.data) if a.ifa_netmask else b""
            # macOS shortens a netmask's sockaddr to the bytes that are set: missing bytes are 0
            mb = (m[4:max(4, min(8, m[0]))] if bsd and m else m[4:8]).ljust(4, b"\0")
            out.append(((a.ifa_name or b"").decode("utf-8", "replace"), socket.inet_ntoa(d[4:8]), socket.inet_ntoa(mb)))
    finally:
        libc.freeifaddrs(head)
    return out


def _windows_nets():
    """(name, ip, mask) of each IPv4 address of each network adapter, from GetAdaptersInfo()."""
    import ctypes
    from ctypes import wintypes

    class IP_ADDR_STRING(ctypes.Structure):
        pass
    IP_ADDR_STRING._fields_ = [("Next", ctypes.POINTER(IP_ADDR_STRING)), ("IpAddress", ctypes.c_char * 16),
                               ("IpMask", ctypes.c_char * 16), ("Context", wintypes.DWORD)]

    class IP_ADAPTER_INFO(ctypes.Structure):
        pass
    IP_ADAPTER_INFO._fields_ = [
        ("Next", ctypes.POINTER(IP_ADAPTER_INFO)), ("ComboIndex", wintypes.DWORD), ("AdapterName", ctypes.c_char * 260),
        ("Description", ctypes.c_char * 132), ("AddressLength", ctypes.c_uint), ("Address", ctypes.c_ubyte * 8),
        ("Index", wintypes.DWORD), ("Type", ctypes.c_uint), ("DhcpEnabled", ctypes.c_uint),
        ("CurrentIpAddress", ctypes.POINTER(IP_ADDR_STRING)), ("IpAddressList", IP_ADDR_STRING),
        ("GatewayList", IP_ADDR_STRING), ("DhcpServer", IP_ADDR_STRING), ("HaveWins", wintypes.BOOL),
        ("PrimaryWinsServer", IP_ADDR_STRING), ("SecondaryWinsServer", IP_ADDR_STRING),
        ("LeaseObtained", ctypes.c_int64), ("LeaseExpires", ctypes.c_int64)]
    get = ctypes.windll.iphlpapi.GetAdaptersInfo
    get.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    size = ctypes.c_ulong(0)
    get(None, ctypes.byref(size))
    if not size.value:
        return []
    buf = ctypes.create_string_buffer(size.value)
    if get(buf, ctypes.byref(size)) != 0:
        return []
    out = []
    p = ctypes.cast(buf, ctypes.POINTER(IP_ADAPTER_INFO))
    while p:
        a = p.contents
        name = a.Description.decode("mbcs", "replace")
        node = a.IpAddressList
        while True:
            out.append((name, node.IpAddress.decode("ascii", "replace"), node.IpMask.decode("ascii", "replace")))
            if not node.Next:
                break
            node = node.Next.contents
        p = a.Next
    return out


def network_interfaces():
    """This computer's IPv4 networks, for discovery: name, address, mask and the network's broadcast address.
    Loopback is left out. Where the system can't be asked, the known addresses get the usual masks
    (255.0.0.0 for the 2.x and 10.x Art-Net ranges, 255.255.255.0 otherwise) and are marked as guessed."""
    try:
        raw, guessed = (_windows_nets() if os.name == "nt" else _posix_nets()), False
    except Exception as e:
        log("Could not list the network interfaces (%s); guessing their masks." % e)
        raw = []
    if not raw:
        raw, guessed = [("", ip, "255.0.0.0" if ip.split(".")[0] in ("2", "10") else "255.255.255.0") for ip in local_ips()], True
    nets, seen = [], set()
    for name, ip, mask in raw:
        if not IPV4.match(ip) or not IPV4.match(mask) or ip in seen or ip.startswith("127.") or ip == "0.0.0.0" or mask == "255.255.255.255":
            continue
        seen.add(ip)
        a, m = struct.unpack("!I", socket.inet_aton(ip))[0], struct.unpack("!I", socket.inet_aton(mask))[0]
        nets.append({"name": name, "ip": ip, "mask": mask, "prefix": bin(m).count("1"),
                     "broadcast": socket.inet_ntoa(struct.pack("!I", (a & m) | (~m & 0xFFFFFFFF))), "guessed": guessed})
    return sorted(nets, key=lambda n: n["ip"])


# The interface's styles and scripts: only files in css/ and js/ (and js/vendor/), named plainly, so nothing else is served
STATIC = re.compile(r"^/(?:css|js|js/vendor)/[A-Za-z0-9_-]+\.(css|js|woff2)$")   # woff2: the fonts in css/
def ui_build():
    """A fingerprint of the interface files (their names, sizes and times): a window that reconnects to a bridge
    serving other files than it runs (JGPix updated while that window stayed open) is told so and offered a reload."""
    h = hashlib.sha1()
    for top in ("index.html", "remote.html", "status.html", "css", "js"):
        p = os.path.join(HERE, top)
        files = [p] if os.path.isfile(p) else sorted(os.path.join(d, f) for d, _, fs in os.walk(p) for f in fs)
        for fn in files:
            try:
                st = os.stat(fn)
            except OSError:
                continue
            h.update(("%s|%d|%d\n" % (os.path.relpath(fn, HERE), st.st_size, st.st_mtime_ns)).encode())
    return h.hexdigest()[:12]


STATIC_TYPES = {"css": "text/css; charset=utf-8", "js": "text/javascript; charset=utf-8", "woff2": "font/woff2"}


class Handler(MediaHandler, http.server.BaseHTTPRequestHandler):
    server_version = "JGPix/" + VERSION
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def send_error(self, code, message=None, explain=None):
        # Python's own error reply says "Connection: close" and the server then ends the connection. Some firewalls
        # on Windows (Avast's) turn a connection ended by the server into a reset, and the browser gets no reply at
        # all instead of the error. So an error goes like any other reply, on a connection kept open, once the
        # request is read in full. A malformed request, one that asked to close, or a large body unread still closes.
        if not self.command or self.close_connection or self.headers.get("Transfer-Encoding") or not self.drain_body():
            return super().send_error(code, message, explain)
        short, long = self.responses.get(code, ("???", "???"))
        body = (self.error_message_format % {"code": code, "message": html.escape(message or short, quote=False),
                                             "explain": html.escape(explain or long, quote=False)}).encode("utf-8", "replace")
        self.send_response(code, message or short)
        self.send_header("Content-Type", self.error_content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def drain_body(self):
        """Reads the body of a request refused before it was read (64 kB at most), so the connection can carry
        the next request. False when it can't: too big, or not all there within a second."""
        n = self.body_length()
        if n == 0:
            return True
        if n > 65536:
            return False
        was = self.connection.gettimeout()
        try:
            self.connection.settimeout(1)
            return len(self.rfile.read(n)) == n
        except OSError:
            return False
        finally:
            self.connection.settimeout(was)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/ws" and self.headers.get("Upgrade", "").lower() == "websocket":
            return self.websocket()
        if path == "/favicon.ico":
            return self.send_file(os.path.join(HERE, "icons", "noupix.ico"), "image/x-icon")
        player = self.server.player
        if player and path in ("/", "/index.html"):   # the page knows from its first line that it is the player
            return self.send_page(os.path.join(HERE, "index.html"), b'<html lang="en">', b'<html lang="en" data-player>')
        if path in ("/", "/index.html"):
            return self.send_file(os.path.join(HERE, "index.html"), "text/html; charset=utf-8")
        if player and self.server.player_web.local_get(self, player, path, VERSION):
            return
        if not player and recording.web_get(self, self.server.recorder, urllib.parse.urlparse(self.path)):
            return
        m = STATIC.match(path)
        if m:
            return self.send_file(os.path.join(HERE, *path.lstrip("/").split("/")), STATIC_TYPES[m.group(1)])
        if path.startswith("/media/"):
            return self.media_get(path[len("/media/"):])
        if path == "/media-info":
            return self.media_info(urllib.parse.urlparse(self.path).query)
        if path.startswith("/package/"):
            return self.package_get(path.split("/")[2])
        self.send_error(404)

    def do_HEAD(self):
        path = urllib.parse.urlparse(self.path).path
        if path.startswith("/media/"):
            return self.media_get(path[len("/media/"):])
        self.send_error(404)

    def send_page(self, fn, old, new):
        """An HTML page with one piece of it replaced"""
        with open(fn, "rb") as f:
            body = f.read().replace(old, new, 1)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, fn, ctype):
        try:
            with open(fn, "rb") as f:
                body = f.read()
        except OSError:
            return self.send_error(404, "%s not found next to noupix.py" % os.path.relpath(fn, HERE))
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def origin_ok(self):
        origin = self.headers.get("Origin")
        if not origin or origin == "null":
            return True
        host = urllib.parse.urlparse(origin).hostname or ""
        return host in ("localhost", "127.0.0.1", "::1") or urllib.parse.urlparse(origin).netloc == self.headers.get("Host")

    def websocket(self):
        if not self.origin_ok():
            return self.send_error(403, "Origin not allowed")
        key = self.headers.get("Sec-WebSocket-Key", "")
        accept = base64.b64encode(hashlib.sha1(key.encode() + WS_GUID).digest()).decode()
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        self.close_connection = True

        art = self.server.artnet
        ws = WebSocket(self.rfile, self.wfile, self.connection)
        player = self.server.player
        first = not self.server.seen_window and not player   # the first window since the bridge started opens the startup project
        self.server.window_count(+1)
        on_node = lambda msg: ws.send_json(msg)
        art.listeners.add(on_node)
        vin_message, vin_closed = self.server.vin.window(ws)
        ws.send_json({
            "t": "hello", "version": VERSION, "build": ui_build(), "bindIp": art.bind_ip, "bindPort": art.bind_port, "protocols": ["artnet", "sacn", "mixed", "ddp"], "share": sharedvideo.PROTO,
            "discovery": art.discovery, "discoveryNote": art.discovery_note, "interfaces": local_ips(),
            "nets": network_interfaces(),
            "nodes": list(art.nodes.values()),
            "remote": self.server.remote.status(),
            "startup": self.server.startup.meta(),
            "platform": platform_info(),
            "player": bool(player),
            **({"startupProject": self.server.startup.first()} if first and self.server.startup.first() else {}),
        })

        def stats():
            last_p, last_f, last_e, last_t = art.packets, art.frames, art.errors, time.time()
            while ws.alive:
                time.sleep(1.0)
                # A ping every second, which browsers answer by themselves (minimised or busy too). A window silent
                # for WS_SILENT is gone though its close never came: the bridge must not drive the lights for it.
                if time.monotonic() - ws.heard > WS_SILENT:
                    log("The JGPix window stopped answering: let go.")
                    ws.drop()
                    break
                ws.send(b"", 9)
                now = time.time()
                dt = max(1e-3, now - last_t)
                # errors: those of the last second only, so "Send error" goes once sending works again (a controller's
                # address put right, the Mac's Local Network permission given) and the app needn't be restarted
                ws.send_json({"t": "stats", "pps": round((art.packets - last_p) / dt), "fps": round((art.frames - last_f) / dt, 1),
                              "errors": art.errors - last_e, "lastError": art.last_error})
                last_p, last_f, last_e, last_t = art.packets, art.frames, art.errors, now
        threading.Thread(target=stats, daemon=True).start()

        try:
            while True:
                op, payload = ws.recv()
                if op == 2 and payload:
                    if not player:
                        self.server.recorder.feed(ws, payload)
                    if payload[0] != 2:   # (2: a frame only to be recorded)
                        art.frame_from(ws, payload)
                elif op == 1 and player and self.player_message(art, ws, payload, player):
                    pass
                elif op == 1:
                    self.handle_message(art, ws, payload, self.server.remote, vin_message, self.server.startup, self.server.recorder if not player else None, self.server.ctlin)
        except (ConnectionError, OSError, ValueError):
            pass
        finally:
            ws.alive = False
            vin_closed()
            self.server.recorder.closed(ws)
            art.trigger.closed(ws)
            self.server.window_count(-1)
            art.listeners.discard(on_node)
            if art.owner is ws:
                art.release(ws)
                log("The JGPix window closed or disconnected while its output was on.")
            self.server.remote.host_gone(ws)
            self.server.ctlin.release(ws)

    @staticmethod
    def player_message(art, ws, payload, player):
        """In Player mode: the page's messages about the show, and nothing that would change what drives the lights or
        open remote control. True when there is nothing more to do."""
        try:
            msg = json.loads(payload.decode("utf-8"))
        except ValueError:
            return True
        if not isinstance(msg, dict) or msg.get("t") in ("remote", "rout", "rhttp", "startup", "ctlin"):
            return True
        if msg.get("t") == "player":
            player.message(ws, msg)
            return True
        # every window asks to send, again and again: the one that does keeps it until it is gone
        return msg.get("t") == "output" and bool(msg.get("on")) and art.owner is not None and art.owner.alive

    @staticmethod
    def handle_message(art, ws, payload, remote=None, vin=None, startup=None, recorder=None, ctlin=None):
        try:
            msg = json.loads(payload.decode("utf-8"))
        except ValueError:
            return
        if not isinstance(msg, dict):
            return
        if msg.get("t") == "output":
            art.set_output(ws, bool(msg.get("on")))
        elif msg.get("t") == "sacn":   # the window's sACN priority (0 to 200), for the frames it sends with sACN
            try:
                ws.sacn_priority = max(0, min(200, int(msg.get("priority"))))
            except (TypeError, ValueError, OverflowError):
                ws.sacn_priority = 100
        elif msg.get("t") == "remote" and remote:
            remote.configure(ws, msg)
        elif msg.get("t") == "vin" and vin:
            vin(msg)
        elif msg.get("t") == "rec" and recorder:
            recorder.message(ws, msg)
        elif msg.get("t") == "trigger" and recorder:
            try:
                art.trigger.message(ws, msg)
            except (KeyError, TypeError, ValueError, OverflowError, OSError) as e:
                log("The trigger for another recorder was not sent: %s" % e)
        elif msg.get("t") == "startup" and startup:
            startup.message(msg)
        elif msg.get("t") == "rout" and remote:
            remote.route(ws, msg)
        elif msg.get("t") == "rhttp" and remote:
            remote.answer(ws, msg)
        elif msg.get("t") == "ctlin" and ctlin:
            ctlin.configure(ws, msg)
        elif msg.get("t") == "poll":
            # WLEDs answer mDNS, whatever port Art-Net has here
            ifaces = msg.get("ifaces")
            art.wled.find([n["ip"] for n in network_interfaces() if isinstance(ifaces, list) and n["ip"] in ifaces])
            if not art.discovery:
                ws.send_json({"t": "error", "msg": "Discovery unavailable: " + art.discovery_note})
                return
            # ArtPoll goes to the broadcast address of each network the page lists by its address ("ifaces"),
            # and to one more address if given. A page from before network choice sends only "broadcast".
            nets = network_interfaces()
            ifaces, extra = msg.get("ifaces"), msg.get("broadcast")
            targets = [n["broadcast"] for n in nets if isinstance(ifaces, list) and n["ip"] in ifaces]
            if isinstance(extra, str) and IPV4.match(extra.strip()):
                targets.append(extra.strip())
            if not isinstance(ifaces, list) and not targets:
                targets = ["255.255.255.255"]
            targets = list(dict.fromkeys(targets))
            since = time.time()
            errors = [e for e in (art.poll(t) for t in targets) if e]
            # once the devices have had time to answer, those on the networks asked that didn't are let go
            asked = [n for n in nets if isinstance(ifaces, list) and n["ip"] in ifaces]
            if asked:
                t = threading.Timer(POLL_WAIT, art.prune, (asked, since))
                t.daemon = True
                t.start()
            ws.send_json({"t": "polled", "targets": targets, "nets": nets})
            for err in errors:
                ws.send_json({"t": "error", "msg": err})


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    # Lets it restart on the same port right after it stops. Not on Windows, where it would let a second
    # copy open the same port instead of moving to the next one.
    allow_reuse_address = os.name != "nt"

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.player = self.player_web = None   # Player mode (player.py)
        self.recorder = recording.Recorder(log)   # recording.py
        self.windows, self.seen_window, self.windows_changed = 0, False, time.monotonic()
        self.windows_lock = threading.Lock()

    def window_count(self, delta):
        """Counts the interface pages connected over the WebSocket."""
        with self.windows_lock:
            self.windows += delta
            self.seen_window = True
            self.windows_changed = time.monotonic()


# --------------------------------------------------------------------------- remote control
# With Remote control switched on (Settings, in the main window), phones, tablets and other computers on the network
# can use nouPix. They get a second web server on all network cards, apart from the local one that only this
# computer reaches: a login page that asks who you are, then
#   programmer  the whole interface, with the password set in the main window
#   operator    the interface with the mapping locked: content, layers, scenes, zone levels
#   remote      a page for phones: play the scenes of each zone and dim the zones
# The main window stays in charge. Every change a device makes is passed to it with the device's role (which the
# device cannot choose: it comes from its login), the main window applies what that role may change and sends the
# result to every device. Remote devices never send Art-Net.

REMOTE_ROLES = ("programmer", "operator", "remote")
REMOTE_PAGES = {"/": "login.html", "/app": "index.html", "/remote": "remote.html"}
# The remote page installs as an app on phones: its manifest, service worker and icons
REMOTE_FILES = {"/remote.webmanifest": ("remote.webmanifest", "application/manifest+json"), "/remote-sw.js": ("remote-sw.js", "text/javascript; charset=utf-8"),
                "/icons/remote-192.png": ("icons/remote-192.png", "image/png"), "/icons/remote-512.png": ("icons/remote-512.png", "image/png"),
                "/icons/remote-maskable-512.png": ("icons/remote-maskable-512.png", "image/png")}
REMOTE_PORT = 8090
REMOTE_MAX_TRIES, REMOTE_LOCK = 8, 60.0   # wrong passwords from one address before it waits, and how long


class RemoteClient:
    def __init__(self, cid, role, ws, sock, addr):
        self.cid, self.role, self.ws, self.sock, self.addr = cid, role, ws, sock, addr

    def close(self, reason=""):
        if reason:
            self.ws.send_json({"t": "bye", "reason": reason})
        self.ws.alive = False
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


class LanServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"


class Remote:
    def __init__(self):
        self.server = None    # the network web server, while remote control is on
        self.port = 0
        self.password = ""
        self.tokens = {}      # login token -> role
        self.clients = {}     # cid -> RemoteClient
        self.host = None      # the main window: its WebSocket on the local server
        self.lock = threading.Lock()
        self.tries = {}       # address -> [wrong passwords, waiting until]
        self.next_cid = 1
        self.http = False     # HTTP triggers (GET /trigger/...) answered, as the main window asks
        self.asked = {}       # an HTTP trigger waiting for the main window: its number -> [Event, (status, reply)]
        self.next_ask = 1

    # ---- from the main window
    def configure(self, ws, msg):
        if not msg.get("on"):
            if self.host in (ws, None):
                self.stop("Remote control was switched off on the main computer.")
            return ws.send_json(self.status())
        try:
            port = int(msg.get("port") or REMOTE_PORT)
        except (TypeError, ValueError):
            port = REMOTE_PORT
        port = min(65535, max(1024, port))
        password = str(msg.get("password") or "")[:200]
        error = None
        with self.lock:
            changed = password != self.password
            self.password, self.host = password, ws
            self.http = msg.get("http") is True
        if changed:   # a new password: whoever logged in with the old one logs in again
            self.forget("programmer", "The programmer password changed on the main computer. Log in again.")
        if self.server and self.port != port:
            self.stop("Remote control moved to another port.")
        if not self.server:
            try:
                srv = LanServer(("0.0.0.0", port), RemoteHandler)
            except OSError as e:
                error = "Port %d is not free (%s). Choose another port." % (port, e.strerror or e)
            else:
                srv.remote = self
                self.server, self.port = srv, port
                threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.25}, daemon=True).start()
                log("Remote control on: %s" % ", ".join(self.urls()))
        ws.send_json(self.status(error))
        with self.lock:
            clients = list(self.clients.values())
        for c in clients:   # the main window may have reloaded: it needs to know who is connected
            ws.send_json({"t": "rjoin", "cid": c.cid, "role": c.role, "addr": c.addr})
            c.ws.send_json({"t": "host", "on": True})

    def route(self, ws, msg):
        """A message from the main window to one device (to), or to every device of some roles."""
        if ws is not self.host or not isinstance(msg.get("m"), dict):
            return
        data = json.dumps(msg["m"])
        to, roles = msg.get("to"), msg.get("roles")
        with self.lock:
            targets = [c for c in self.clients.values() if (to is None or c.cid == to) and (not isinstance(roles, list) or c.role in roles)]
        for c in targets:
            c.ws.send(data)

    def trigger(self, path):
        """An HTTP trigger (GET /trigger/..., from show control software, a Stream Deck, a script): the main window
        carries it out, as it does a device's messages, and says how it went. Returns (http status, reply)."""
        with self.lock:
            if not self.http:
                return 404, {"error": "HTTP triggers are off. Turn them on in JGPix: the Remote control menu, HTTP triggers."}
            host = self.host
            if host is None:
                return 503, {"error": "The main JGPix window is not open."}
            n = self.next_ask
            self.next_ask += 1
            waiting = self.asked[n] = [threading.Event(), None]
        host.send_json({"t": "rhttp", "id": n, "path": path})
        waiting[0].wait(3)
        with self.lock:
            self.asked.pop(n, None)
        return waiting[1] or (504, {"error": "The main JGPix window did not answer."})

    def answer(self, ws, msg):
        """The main window's answer to an HTTP trigger"""
        if ws is not self.host:
            return
        with self.lock:
            waiting = self.asked.get(msg.get("id"))
        if waiting:
            try:
                status = min(599, max(200, int(msg.get("status"))))
            except (TypeError, ValueError):
                status = 500
            body = msg.get("body")
            waiting[1] = (status, body if isinstance(body, dict) else {})
            waiting[0].set()

    def host_gone(self, ws):
        with self.lock:
            if self.host is not ws:
                return
            self.host = None
            clients = list(self.clients.values())
        for c in clients:
            c.ws.send_json({"t": "host", "on": False})

    def stop(self, reason):
        srv, self.server = self.server, None
        self.forget(None, reason)
        with self.lock:
            self.tokens.clear()
        if srv:
            threading.Thread(target=lambda: (srv.shutdown(), srv.server_close()), daemon=True).start()
            log("Remote control off.")

    def forget(self, role, reason):
        with self.lock:
            self.tokens = {t: r for t, r in self.tokens.items() if role is not None and r != role}
            gone = [c for c in self.clients.values() if role is None or c.role == role]
        for c in gone:
            c.close(reason)

    def urls(self):
        return ["http://%s:%d/" % (ip, self.port) for ip in local_ips() if not ip.startswith("127.")] or ["http://127.0.0.1:%d/" % self.port]

    def status(self, error=None):
        with self.lock:
            clients = [{"cid": c.cid, "role": c.role, "addr": c.addr} for c in self.clients.values()]
        return {"t": "remote", "on": bool(self.server), "port": self.port, "urls": self.urls() if self.server else [],
                "error": error, "clients": clients, "hasPassword": bool(self.password)}

    # ---- from the devices
    def login(self, addr, role, password):
        """Returns (http status, reply)."""
        if role not in REMOTE_ROLES:
            return 400, {"error": "Choose programmer, operator or remote."}
        if role == "programmer":
            now = time.time()
            with self.lock:
                tries, until = self.tries.get(addr, [0, 0])
            if until > now:
                return 429, {"error": "Too many wrong passwords. Try again in %d s." % (until - now + 1)}
            if not self.password:
                return 403, {"error": "No programmer password is set on the main computer (Settings, Remote control)."}
            if not hmac.compare_digest(password.encode("utf-8"), self.password.encode("utf-8")):
                time.sleep(0.6)   # slows down guessing
                with self.lock:
                    tries += 1
                    self.tries[addr] = [0, now + REMOTE_LOCK] if tries >= REMOTE_MAX_TRIES else [tries, 0]
                return 401, {"error": "Wrong password."}
            with self.lock:
                self.tries.pop(addr, None)
        token = secrets.token_urlsafe(18)
        with self.lock:
            self.tokens[token] = role
        return 200, {"token": token, "role": role}

    def join(self, token, ws, sock, addr):
        with self.lock:
            role = self.tokens.get(token)
            if not role or not self.server:
                return None
            c = RemoteClient(self.next_cid, role, ws, sock, addr)
            self.next_cid += 1
            self.clients[c.cid] = c
            host = self.host
        ws.send_json({"t": "hello", "role": role, "cid": c.cid, "version": VERSION, "host": host is not None})
        if host:
            host.send_json({"t": "rjoin", "cid": c.cid, "role": role, "addr": addr})
        log("Remote %s connected from %s." % (role, addr))
        return c

    def leave(self, c):
        with self.lock:
            self.clients.pop(c.cid, None)
            host = self.host
        if host:
            host.send_json({"t": "rleave", "cid": c.cid})

    def message(self, c, payload):
        try:
            m = json.loads(payload.decode("utf-8"))
        except ValueError:
            return
        host = self.host
        if isinstance(m, dict) and host:
            host.send_json({"t": "rmsg", "cid": c.cid, "role": c.role, "m": m})


class RemoteHandler(Handler):
    """The network web server of remote control: its pages, the interface's files, logging in, and devices' WebSocket."""

    def do_HEAD(self):   # the media library is this computer's only
        self.send_error(404)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/rws" and self.headers.get("Upgrade", "").lower() == "websocket":
            return self.remote_socket()
        if path == "/favicon.ico":
            return self.send_file(os.path.join(HERE, "icons", "noupix.ico"), "image/x-icon")
        if path == "/trigger" or path.startswith("/trigger/"):
            status, reply = self.server.remote.trigger(self.path)
            return self.send_json(status, reply)
        if path == "/info":
            r = self.server.remote
            return self.send_json(200, {"version": VERSION, "hasPassword": bool(r.password), "host": r.host is not None})
        if path in REMOTE_PAGES:
            return self.send_file(os.path.join(HERE, REMOTE_PAGES[path]), "text/html; charset=utf-8")
        if path in REMOTE_FILES:
            fn, ctype = REMOTE_FILES[path]
            return self.send_file(os.path.join(HERE, *fn.split("/")), ctype)
        m = STATIC.match(path)
        if m:
            return self.send_file(os.path.join(HERE, *path.lstrip("/").split("/")), STATIC_TYPES[m.group(1)])
        self.send_error(404)

    def do_POST(self):
        if urllib.parse.urlparse(self.path).path != "/login" or not self.same_origin():
            return self.send_error(404)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8")) if 0 < n <= 4096 else {}
        except (ValueError, OSError):
            body = {}
        if not isinstance(body, dict):
            body = {}
        status, reply = self.server.remote.login(self.client_address[0], body.get("role"), str(body.get("password") or ""))
        self.send_json(status, reply)

    def send_json(self, status, obj):
        data = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def same_origin(self):
        origin = self.headers.get("Origin")
        return not origin or urllib.parse.urlparse(origin).netloc == self.headers.get("Host")

    def remote_socket(self):
        if not self.same_origin():
            return self.send_error(403, "Origin not allowed")
        token = (urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("token") or [""])[0]
        key = self.headers.get("Sec-WebSocket-Key", "")
        accept = base64.b64encode(hashlib.sha1(key.encode() + WS_GUID).digest()).decode()
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        self.close_connection = True
        ws = WebSocket(self.rfile, self.wfile, self.connection)
        remote = self.server.remote
        c = remote.join(token, ws, self.connection, self.client_address[0])
        if not c:
            ws.send_json({"t": "denied", "reason": "Log in again: JGPix was restarted or remote control was switched off and on."})
            return
        try:
            while ws.alive:
                op, payload = ws.recv()
                if op == 1:
                    remote.message(c, payload)
        except (ConnectionError, OSError, ValueError):
            pass
        finally:
            ws.alive = False
            remote.leave(c)


# --------------------------------------------------------------------------- background mode
# BACKGROUND: the apps have no terminal window, so there is nothing to close to stop the server. Instead it
# stops by itself a few seconds after the last nouPix window closes; starting it again while it runs
# only opens another window to the running copy; and what it would print goes to a log file.

LOG_FILE = os.path.join(os.path.expanduser("~"), ".noupix", "noupix.log")
QUIT_AFTER_CLOSE = 10.0     # seconds with no window before it stops (a page reload takes far less)
QUIT_IF_NO_WINDOW = 120.0   # ...or after starting, if no window ever connects


def log_to_file():
    """Sends print() and errors to LOG_FILE, started afresh each run."""
    try:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        sys.stdout = sys.stderr = open(LOG_FILE, "w", buffering=1, encoding="utf-8", errors="replace")
    except OSError:
        sys.stdout = sys.stderr = open(os.devnull, "w")


def alert(msg):
    """Shows an error where the user sees it, since there is no terminal to print it in."""
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, msg, "JGPix", 0x10)  # MB_ICONERROR
        elif sys.platform == "darwin":
            text = msg.replace("\\", "\\\\").replace('"', '\\"')
            subprocess.run(["osascript", "-e", 'display alert "JGPix" message "%s" as critical' % text],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600)
    except Exception:
        pass


def running_copy(host, first_port):
    """The address of a JGPix already running on one of the ports this one would try, or None."""
    for port in range(first_port, first_port + 10):
        conn = http.client.HTTPConnection(host, port, timeout=0.5)
        try:
            conn.request("GET", "/favicon.ico")
            if conn.getresponse().getheader("Server", "").startswith("JGPix/"):   # not the original nouPix, which can run beside it
                return "http://%s:%d/" % (host, port)
        except (OSError, http.client.HTTPException):
            pass
        finally:
            conn.close()
    return None


def stop_when_input_closes(server):
    """--embedded: the desktop app holds this process's stdin open and closes it when it quits,
    and the bridge stops with it instead of being left running without a window."""
    try:
        while sys.stdin.buffer.read(4096):
            pass
    except (OSError, ValueError):
        pass
    log("The JGPix app closed. Stopping.")
    server.shutdown()


def stop_when_parent_ends(server, pid):
    """--parent-pid: if the app is killed, its stdin pipe may stay open (on macOS and Linux the bridge inherits other
    copies of it), so the bridge also checks every second that the app is still there."""
    while process_alive(pid) and (os.name == "nt" or os.getppid() == pid):
        time.sleep(1.0)
    log("The JGPix app is gone. Stopping.")
    server.shutdown()


def process_alive(pid):
    if os.name == "nt":
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel32.CloseHandle(handle)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def keep_window_open(server, open_ui):
    """Player mode without the desktop app: a window that closed or crashed is opened again."""
    while True:
        time.sleep(1.0)
        with server.windows_lock:
            gone, idle = server.windows <= 0, time.monotonic() - server.windows_changed
        if gone and idle > 30:
            log("No JGPix window: opening one.")
            with server.windows_lock:
                server.windows_changed = time.monotonic()
            open_ui()


def quit_when_closed(server):
    while True:
        time.sleep(1.0)
        with server.windows_lock:
            windows, seen, idle = server.windows, server.seen_window, time.monotonic() - server.windows_changed
        if windows <= 0 and idle > (QUIT_AFTER_CLOSE if seen else QUIT_IF_NO_WINDOW):
            log("No JGPix window open%s. Stopping." % ("" if seen else " since it started"))
            server.shutdown()
            return


# --------------------------------------------------------------------------- app window

# Chromium switches that stop the browser from slowing down or pausing a window that is
# minimised, covered by other windows or in the background. They only apply to a browser
# started with its own profile, which is why nouPix gets a separate window and profile.
KEEP_RUNNING = ["--disable-background-timer-throttling", "--disable-renderer-backgrounding",
                "--disable-backgrounding-occluded-windows"]
PROFILE = os.path.join(os.path.expanduser("~"), ".noupix", "browser-profile")
# this app was called openLedMapper, and Weft before that: the first of their folders found is moved
OLD_HOMES = [os.path.join(os.path.expanduser("~"), ".openledmapper"), os.path.join(os.path.expanduser("~"), ".weft")]


def find_browser():
    """Chrome, Edge, Chromium or Brave, in that order of preference."""
    if sys.platform == "win32":
        roots = [os.environ.get(k) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        rel = [r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe",
               r"BraveSoftware\Brave-Browser\Application\brave.exe"]
        found = [os.path.join(r, p) for p in rel for r in roots if r]
    elif sys.platform == "darwin":
        apps = ["Google Chrome", "Microsoft Edge", "Chromium", "Brave Browser"]
        found = [os.path.join(d, a + ".app", "Contents", "MacOS", a)
                 for a in apps for d in ("/Applications", os.path.expanduser("~/Applications"))]
    else:
        found = [shutil.which(n) for n in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
                                             "microsoft-edge", "brave-browser")]
    return next((p for p in found if p and os.path.isfile(p)), None)


def profile_dir():
    """The window's own browser profile. The first time, the one openLedMapper (or Weft) used is moved here, with
    the project kept in it; if that window is still open, its profile is used where it is."""
    new_home = os.path.dirname(PROFILE)
    old_home = next((d for d in OLD_HOMES if os.path.isdir(d)), None)
    if os.path.exists(new_home) or not old_home:
        return PROFILE
    old = os.path.join(old_home, "browser-profile")
    if os.path.lexists(os.path.join(old, "SingletonLock")):  # the old window is open (macOS, Linux)
        return old
    try:
        os.rename(old_home, new_home)
        log("Moved the window profile from %s to %s (the app had another name before)." % (old_home, new_home))
        return PROFILE
    except OSError:  # in use (Windows)
        return old


def open_window(exe, url, kiosk=False):
    profile = profile_dir()
    os.makedirs(profile, exist_ok=True)
    args = [exe, "--app=" + url, "--user-data-dir=" + profile, "--no-first-run", "--no-default-browser-check"] + KEEP_RUNNING
    if kiosk:   # full screen, and no question about the last time it was cut off by a power failure
        args += ["--kiosk", "--hide-crash-restore-bubble", "--autoplay-policy=no-user-gesture-required"]
    kw = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":  # keep the browser open when this console window closes or gets Ctrl+C
        kw["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kw["start_new_session"] = True
    subprocess.Popen(args, **kw)


def main():
    ap = argparse.ArgumentParser(description="JGPix - local server and Art-Net bridge")
    ap.add_argument("--port", type=int, default=8080, help="web interface port (default 8080)")
    ap.add_argument("--host", default="127.0.0.1", help="web interface address (use 0.0.0.0 to reach it from other devices)")
    ap.add_argument("--bind-ip", default="0.0.0.0", help="network card to send Art-Net from (default: all)")
    ap.add_argument("--bind-port", type=int, default=ARTNET_PORT, help="local UDP port (default 6454; 0 = any, disables discovery)")
    ap.add_argument("--default-browser", action="store_true", help="open the interface in your default browser instead of its own window")
    ap.add_argument("--browser-path", help="Chrome, Edge or Chromium executable for its window (found automatically)")
    ap.add_argument("--no-browser", action="store_true", help="don't open any window")
    ap.add_argument("--background", action="store_true", help="run without a terminal: log to %s and stop when the "
                    "last window closes" % LOG_FILE.replace("%", "%%"))
    ap.add_argument("--embedded", action="store_true", help="run inside the desktop app: no window, prints 'READY <address>' "
                    "once listening, and stops when its input closes (when the app quits)")
    ap.add_argument("--project", help="a .noupix project to open when the first window opens (instead of the one chosen in Settings)")
    ap.add_argument("--player", metavar="FOLDER", help="Player mode, for a permanent installation: plays the show in this folder by its "
                    "schedule.csv, with no editor (docs/player.md)")
    ap.add_argument("--status-port", type=int, default=REMOTE_PORT, help="with --player: the status page's port on the network (default %d, 0 for none)" % REMOTE_PORT)
    ap.add_argument("--ndi-lib", help="the NDI library to use (found automatically where NDI Tools installs it)")
    ap.add_argument("--omt-lib", help="the OMT library, libomt (looked for in ~/.noupix/omt, next to JGPix, and the usual places)")
    ap.add_argument("--omt-helper", action="store_true", help=argparse.SUPPRESS)   # OMT's own process (OmtProcess)
    ap.add_argument("--share-helper", action="store_true", help=argparse.SUPPRESS)   # Syphon's or Spout's (ShareProcess)
    ap.add_argument("--parent-pid", type=int, help="with --embedded: also stop if this process (the app) disappears")
    args = ap.parse_args()
    if args.omt_helper:
        omt_helper(args.omt_lib)
        return
    if args.share_helper:
        sharedvideo.helper()
        return
    if args.embedded:
        args.no_browser, args.background = True, False
    if args.player and args.background:
        sys.exit("--player runs until it is stopped: use it without --background.")
    background = args.background
    if background and not args.no_browser and show_running_copy(args):
        return
    if background:
        log_to_file()
        try:
            run(args, background)
        except SystemExit as e:
            if e.code not in (None, 0):
                alert(str(e.code))
            raise
        except Exception:
            import traceback
            traceback.print_exc()
            alert("JGPix stopped because of an error. Details are in %s" % LOG_FILE)
            sys.exit(1)
    else:
        run(args, background)


def start_player(server, art, args):
    """Player mode: the folder's show and schedule in charge, and the status page on the network."""
    import player
    server.player_web = player
    server.player = p = player.Player(args.player, art, MediaHandler.package_read, log)
    if args.status_port:
        player.status_server(p, args.status_port, Handler, LanServer, STATIC_TYPES, HERE, VERSION,
                             lambda port: ["http://%s:%d/" % (ip, port) for ip in local_ips() if not ip.startswith("127.")])
    else:
        p.status_error = None
    threading.Thread(target=p.run, daemon=True).start()


def show_running_copy(args):
    """If JGPix is already running, opens another window to it (instead of starting a second copy
    with its own port, without discovery) and returns True. Leaves the running copy's log alone."""
    url = running_copy(shown_host(args), args.port)
    if not url:
        return False
    exe = None if args.default_browser else (args.browser_path or find_browser())
    if exe:
        try:
            open_window(exe, url)
            return True
        except OSError:
            pass
    webbrowser.open(url)
    return True


def shown_host(args):
    return "127.0.0.1" if args.host in ("0.0.0.0", "") else args.host


def run(args, background):
    art = ArtNet(args.bind_ip, args.bind_port)
    server = None
    for port in range(args.port, args.port + 10):
        try:
            server = Server((args.host, port), Handler)
            break
        except OSError:
            continue
    if server is None:
        sys.exit("Could not open a web port between %d and %d." % (args.port, args.port + 9))
    server.artnet = art
    server.remote = Remote()
    server.vin = VideoIn(args.ndi_lib, args.omt_lib)
    server.ctlin = ControlIn(art)
    server.startup = Startup(None if args.player else args.project)
    if args.player:
        start_player(server, art, args)
    url = "http://%s:%d/" % (shown_host(args), server.server_address[1])

    exe = None if args.no_browser or args.default_browser else (args.browser_path or find_browser())
    print("")
    print("  JGPix %s" % VERSION)
    print("  Interface   %s" % url)
    if exe:
        print("  Window      own window (%s), keeps running when hidden" % os.path.basename(exe))
    elif not args.no_browser:
        print("  Window      default browser: output can slow down when that window is hidden%s"
              % ("" if args.default_browser else " (no Chrome or Edge found)"))
    print("  Art-Net     sending from %s:%d" % (art.bind_ip, art.bind_port))
    if art.discovery:
        print("  Discovery   on (listening on UDP %d)" % ARTNET_PORT)
    else:
        print("  Discovery   off - %s" % art.discovery_note)
    print("  This PC     %s" % ", ".join(local_ips()))
    if args.player:
        print("  Player      %s" % server.player.folder)
    if args.embedded:
        print("  Stops       when the JGPix app quits")
    elif background and not args.no_browser:
        print("  Stops       %d s after the last JGPix window closes" % QUIT_AFTER_CLOSE)
    else:
        print("  Press Ctrl+C to stop.")
    print("")

    def open_ui():
        if exe:
            try:
                return open_window(exe, url, kiosk=bool(args.player))
            except OSError as e:
                log("Could not start %s (%s). Opening the default browser instead." % (exe, e.strerror or e))
        webbrowser.open(url)
    if args.embedded:
        print("READY %s" % url, flush=True)
        threading.Thread(target=stop_when_input_closes, args=(server,), daemon=True).start()
        if args.parent_pid:
            threading.Thread(target=stop_when_parent_ends, args=(server, args.parent_pid), daemon=True).start()
    if args.player:   # Quit player: the desktop app stops its bridge itself, and would start one that just ended again
        server.player.quit = (lambda: print("PLAYER-QUIT", flush=True)) if args.embedded else server.shutdown
    if not args.no_browser:
        threading.Timer(0.6, open_ui).start()
        if args.player:
            threading.Thread(target=keep_window_open, args=(server, open_ui), daemon=True).start()
        elif background:
            threading.Thread(target=quit_when_closed, args=(server,), daemon=True).start()
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\n  Stopped.")


if __name__ == "__main__":
    main()
