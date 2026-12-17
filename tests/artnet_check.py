#!/usr/bin/env python3
# Does a device's ArtPollReply follow Art-Net 4? Polls it and checks the reply field by field: each check PASS,
# WARN (allowed, but unusual or not what nouPix needs) or FAIL (against the standard), then how nouPix reads the
# device: by the standard, and as nouPix reads it (they should agree).
# Also: whether the reply came unicast to this computer (Art-Net 4) or broadcast, whether the device answers on its
# own before being polled, and with --data whether "data being output" follows real data. Standard library only;
# quit nouPix first (both want UDP 6454). It finds this computer's networks with poll_dump.py, beside it.
#
#   python3 tests/artnet_check.py --ip 10.0.0.50 --expect artnet     the device set to Art-Net
#   python3 tests/artnet_check.py --ip 10.0.0.50 --expect sacn       the device set to sACN
#   python3 tests/artnet_check.py --ip 10.0.0.50 --expect both       Art-Net, then asks you to switch it to sACN
#   python3 tests/artnet_check.py --net 10                           every device on the network card 10.x
#   python3 tests/artnet_check.py --ip 10.0.0.50 --expect artnet --data   also sends 3 s of black to its first
#                                                                         output (turns its lights off meanwhile)
#   --raw prints the whole reply in hex, --quiet 0 skips listening before the poll
import argparse, os, socket, struct, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import poll_dump as pd

PORT, SACN_PORT = 6454, 5568
OP_POLL, OP_REPLY, OP_DMX = 0x2000, 0x2100, 0x5000
POLL = b"Art-Net\x00" + struct.pack("<H", OP_POLL) + bytes([0, 14, 0x02, 0])   # ProtVer 14, reply on change
PORT_PROTOCOLS = {0: "DMX512", 1: "MIDI", 2: "Avab", 3: "Colortran CMX", 4: "ADB 62.5", 5: "Art-Net", 6: "DALI"}
STYLES = {0: "node", 1: "controller", 2: "media server", 3: "route", 4: "backup", 5: "config", 6: "visualiser"}
INDICATORS = ["unknown", "locate / identify", "mute", "normal"]
AUTHORITY = ["unknown", "front panel", "network or web", "not used (invalid)"]


class Report:
    def __init__(self):
        self.lines, self.fails, self.warns = [], 0, 0

    def add(self, level, what, detail=""):
        if level == "FAIL": self.fails += 1
        if level == "WARN": self.warns += 1
        self.lines.append("  %-4s  %s%s" % (level, what, ("\n          " + detail) if detail else ""))

    def ok(self, cond, what, fail_detail="", level="FAIL"):
        self.add("PASS" if cond else level, what, "" if cond else fail_detail)
        return cond

    def note(self, what):
        self.lines.append("        " + what)


def terminated(field):
    return b"\x00" in field


def text(b):
    return b.split(b"\x00")[0].decode("latin-1", "replace").strip()


def standard_sacn(d):
    """The sACN bit read as Art-Net 4 has it: GoodOutputA bit 0 on the output ports (any port when none is one)."""
    n = min(d[173], 4)
    outs = [i for i in range(n) if d[174 + i] & 0x80]
    return all(d[182 + i] & 1 for i in outs) if outs else any(d[182 + i] & 1 for i in range(n))


def check(d, src, dst, mine, expect, before_poll, sent_data=None):
    """Every check on one reply. dst: the address it was sent to (None where this system can't tell); mine: this
    computer's addresses; expect: 'artnet', 'sacn' or None; sent_data: None, or whether data was flowing meanwhile."""
    r = Report()
    at = lambda i: d[i] if len(d) > i else 0
    # ---- the packet
    r.ok(d[:8] == b"Art-Net\x00" and struct.unpack("<H", d[8:10])[0] == OP_REPLY, "ID Art-Net and OpCode 0x2100")
    if len(d) < 207:
        r.add("FAIL", "length %d bytes: shorter than the 207 every Art-Net 3 reply has" % len(d))
    else:
        r.ok(len(d) >= 239, "length %d bytes (Art-Net 4: 239)" % len(d), "Shorter replies are read, but the fields after byte %d are missing." % len(d), "WARN")
    r.ok(d[14:16] == b"\x36\x19", "Port field 0x1936 (6454, low byte first)", "It holds %02x %02x." % (d[14], d[15]))
    ip = socket.inet_ntoa(d[10:14])
    r.ok(ip == src, "IP field %s is the address it answered from" % ip, "It answered from %s." % src, "WARN")
    # ---- how it was sent
    if before_poll:
        r.add("WARN", "it answered before being polled (on its own, or to another program's poll)",
              "Art-Net 4 nodes answer ArtPoll; replying unasked at link-up or an address change is no longer expected.")
    if dst is None:
        r.note("Unicast or broadcast: this system can't tell (Linux and macOS can).")
    elif dst in mine:
        r.add("PASS", "sent unicast to this computer (%s), as Art-Net 4 asks" % dst)
    else:
        r.add("FAIL", "sent to %s, not to this computer: broadcast" % dst, "Art-Net 4 nodes reply unicast to the controller that polled.")
    # ---- who it is
    vh, vl = d[16], d[17]
    r.ok((vh, vl) != (0, 0), "VersInfo (firmware) %d.%d" % (vh, vl), "0.0 says nothing about the firmware.", "WARN")
    oem = struct.unpack(">H", d[20:22])[0]
    esta = struct.unpack("<H", d[24:26])[0]
    r.note("OEM 0x%04x   ESTA 0x%04x   UBEA %d" % (oem, esta, d[22]))
    r.ok(terminated(d[26:44]), "ShortName %r ends with a zero within its 18 bytes" % text(d[26:44]))
    r.ok(terminated(d[44:108]), "LongName %r ends with a zero within its 64 bytes" % text(d[44:108]))
    r.ok(terminated(d[108:172]), "NodeReport ends with a zero within its 64 bytes", level="WARN")
    r.note("NodeReport %r" % text(d[108:172]))
    # ---- Status1
    s1 = d[23]
    r.note("Status1 0x%02x: indicators %s, address set by %s, booted from %s, RDM %s, UBEA %s" % (
        s1, INDICATORS[s1 >> 6], AUTHORITY[(s1 >> 4) & 3], "ROM" if s1 & 4 else "flash", "yes" if s1 & 2 else "no", "yes" if s1 & 1 else "no"))
    r.ok(not s1 & 0x08, "Status1 bit 3 (unused) is zero", "Set: the bits may be in reverse order.")
    r.ok((s1 >> 4) & 3 != 3, "Status1 address authority is a valid value", "Bits 5-4 are 11, which Art-Net 4 says is not used.")
    if s1 >> 6 == 0 and s1 & 0x03 == 0x03:
        r.add("WARN", "Status1 looks reversed: indicators unknown but RDM and UBEA both set",
              "0x%02x reversed is 0x%02x." % (s1, int("{:08b}".format(s1)[::-1], 2)))
    # ---- ports
    n_hi, n = d[172], d[173]
    r.ok(n_hi == 0, "NumPortsHi is 0", "It is %d." % n_hi, "WARN")
    if not r.ok(1 <= n <= 4, "NumPorts %d (1 to 4)" % n, "With no ports, the device's universes can't be discovered." if n == 0 else "More than 4 ports in one reply isn't allowed: one reply per 4 ports (bind index)."):
        n = min(n, 4)
    net, sub = d[18] & 0x7F, d[19] & 0x0F
    r.ok(not d[18] & 0x80 and not d[19] & 0xF0, "NetSwitch %d and SubSwitch %d in range" % (net, sub), "NetSwitch 0x%02x, SubSwitch 0x%02x: their unused bits are set." % (d[18], d[19]), "WARN")
    outs = []
    for i in range(n):
        t, gi, ga, gb = d[174 + i], d[178 + i], d[182 + i], at(213 + i)
        sw_in, sw_out = d[186 + i], d[190 + i]
        univ_out = (net << 8) | (sub << 4) | (sw_out & 0x0F)
        univ_in = (net << 8) | (sub << 4) | (sw_in & 0x0F)
        is_out, is_in = bool(t & 0x80), bool(t & 0x40)
        if is_out: outs.append(i)
        r.note("port %d: PortTypes 0x%02x (%s, %s), universe out %d, in %d" % (
            i + 1, t, "output and input" if is_out and is_in else "output" if is_out else "input" if is_in else "neither",
            PORT_PROTOCOLS.get(t & 0x3F, "protocol %d?" % (t & 0x3F)), univ_out, univ_in))
        r.ok(is_out or is_in, "port %d is an output or an input" % (i + 1), "PortTypes says neither.", "WARN")
        r.ok(not (is_out and is_in), "port %d has one direction" % (i + 1), "Both output and input set: a controller can't tell which it is.", "WARN")
        r.ok((t & 0x3F) in PORT_PROTOCOLS, "port %d protocol %d is a known one" % (i + 1, t & 0x3F), level="WARN")
        r.note("        GoodOutputA %s" % pd.bits(ga, pd.GOOD_OUT_A))
        r.note("        GoodOutputB %s" % pd.bits(gb, pd.GOOD_OUT_B))
        r.note("        GoodInput   %s" % pd.bits(gi, pd.GOOD_IN))
        if is_out:
            if expect == "artnet":
                r.ok(not ga & 1, "port %d GoodOutputA bit 0 clear: outputs Art-Net" % (i + 1),
                     "Set, which says sACN." + (" 0x01 is 'data being output' (0x80) in reverse bit order." if ga == 0x01 else ""))
            elif expect == "sacn":
                r.ok(ga & 1, "port %d GoodOutputA bit 0 set: outputs sACN" % (i + 1), "Clear, which says Art-Net.")
                r.ok(univ_out >= 1, "port %d universe %d: an sACN universe (1 to 63999)" % (i + 1, univ_out), "Universe 0 doesn't exist in sACN; check which number the device shows.", "WARN")
            if sent_data is False:
                r.ok(not ga & 0x80, "port %d not 'data being output' while nothing is sent" % (i + 1),
                     "Bit 7 is set with no data from here: another source sends to it, or polling sets it.", "WARN")
            elif sent_data is True:
                r.ok(ga & 0x80, "port %d 'data being output' while data is sent" % (i + 1), "Bit 7 stays clear while data reaches its universe.")
        r.ok(not gi & 0x02, "port %d GoodInput bit 1 (unused) is zero" % (i + 1), "Set: the bits may be in reverse order.", "WARN")
    # ---- the rest
    pri = at(194)
    if not r.ok(pri <= 200, "AcnPriority %d (0 to 200)" % pri):
        pass
    elif pri != 100:
        r.add("WARN", "AcnPriority %d: most devices use 100, the sACN default" % pri)
    st = at(200)
    r.ok(st == 0, "Style %d (%s)" % (st, STYLES.get(st, "unknown")), "A node's Style is 0.", "WARN")
    mac = d[201:207] if len(d) >= 207 else b""
    r.ok(mac and any(mac), "MAC %s" % (":".join("%02x" % b for b in mac) or "-"), "Missing or all zeros: a controller can't tell this device from another at the same address.", "WARN")
    if len(d) >= 212:
        r.note("BindIp %s   BindIndex %d%s" % (socket.inet_ntoa(d[207:211]), d[211], " (0: an Art-Net 3 device)" if d[211] == 0 else ""))
    s2 = at(212)
    r.note("Status2 %s" % pd.bits(s2, pd.STATUS2))
    r.ok(s2 & 0x08, "Status2 bit 3: 15-bit port addresses (Art-Net 3 and 4)", level="WARN")
    if expect in ("artnet", "sacn"):
        r.ok(s2 & 0x10, "Status2 bit 4: can switch between Art-Net and sACN", "Clear, while the device does switch.", "WARN")
    r.note("Status3 %s" % pd.bits(at(217), pd.STATUS3))
    spare = d[197:200] + (d[228:239] if len(d) >= 239 else b"")
    r.ok(not any(spare), "Spare and Filler bytes are zero", "Some are set.", "WARN")
    # ---- what nouPix makes of it
    by_std = standard_sacn(d) if n else None
    nx = pd.noupix_module()
    by_nx = bool(nx.reply_sacn(d)) if nx and hasattr(nx, "reply_sacn") else None
    name = lambda v: "can't tell (no ports)" if v is None else ("sACN" if v else "Art-Net")
    r.note("")
    r.note("By the standard it is: %s" % name(by_std))
    if by_nx is not None:
        r.note("nouPix reads it now as: %s" % name(by_nx))
    if expect in ("artnet", "sacn"):
        want = expect == "sacn"
        r.ok(by_std == want, "by the standard it reads as %s, as set" % expect, "It reads as %s." % name(by_std))
        if by_nx is not None and by_nx != want:
            r.add("WARN", "nouPix today reads it as %s, not %s" % (name(by_nx), expect))
    return r, by_std


def open_socket():
    global DST
    s = pd.sock()
    # the address each reply was sent to, where the system tells: Linux IP_PKTINFO, macOS IP_RECVDSTADDR
    # (Python doesn't always name them: Linux's IP_PKTINFO is 8, macOS's IP_RECVDSTADDR 7)
    known = {"linux": ("IP_PKTINFO", 8), "darwin": ("IP_RECVDSTADDR", 7)}
    for name in ("IP_PKTINFO", "IP_RECVDSTADDR"):
        opt = getattr(socket, name, None)
        if opt is None and known.get(sys.platform, ("",))[0] == name:
            opt = known[sys.platform][1]
        if opt is not None and hasattr(s, "recvmsg"):
            try:
                s.setsockopt(socket.IPPROTO_IP, opt, 1); DST = (name, opt); break
            except OSError:
                pass
    return s


DST = None


def receive(s):
    if not DST:
        d, addr = s.recvfrom(2048)
        return d, addr, None
    d, anc, _, addr = s.recvmsg(2048, 256)
    dst = None
    for level, typ, data in anc:
        if level == socket.IPPROTO_IP and typ == DST[1]:
            dst = socket.inet_ntoa(data[8:12]) if DST[0] == "IP_PKTINFO" else socket.inet_ntoa(data[:4])
    return d, addr, dst


def collect(s, targets, keep, seconds, poll=True):
    """Replies for `seconds` (polling first unless told not to), the last one per device."""
    if poll: pd.poll(s, targets)
    got, stop = {}, time.time() + seconds
    while time.time() < stop:
        try:
            d, addr, dst = receive(s)
        except socket.timeout:
            continue
        if len(d) < 10 or d[:8] != b"Art-Net\x00" or struct.unpack("<H", d[8:10])[0] != OP_REPLY or not keep(addr[0]):
            continue
        got[(addr[0], d[211] if len(d) > 211 else 0)] = (d, addr[0], dst)
    return got


def artdmx(universe, seq):
    # ID, OpCode (low byte first), ProtVer 14, Sequence, Physical, SubUni, Net, Length (high byte first), the data
    return (b"Art-Net\x00" + struct.pack("<H", OP_DMX) + bytes([0, 14, seq, 0, universe & 0xFF, (universe >> 8) & 0x7F])
            + struct.pack(">H", 512) + bytes(512))


CID = bytes.fromhex("6e6f7550697820636865636b00000001")


def e131(universe, seq):
    n = 512
    return (b"\x00\x10\x00\x00ASC-E1.17\x00\x00\x00" + struct.pack(">HI", 0x7000 | (110 + n), 0x04) + CID
            + struct.pack(">HI", 0x7000 | (88 + n), 0x02) + b"Art-Net check".ljust(64, b"\x00")
            + struct.pack(">BHBBH", 100, 0, seq, 0, universe)
            + struct.pack(">HBBHHH", 0x7000 | (11 + n), 0x02, 0xA1, 0, 1, n + 1) + b"\x00" + bytes(n))


def send_black(s, ip, universe, proto, seconds):
    """Black on one universe for `seconds`, 30 times a second: ArtDmx, or sACN to both readings of its number."""
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    stop, seq = time.time() + seconds, 1
    while time.time() < stop:
        if proto == "sacn":
            for uni in {max(universe, 1), universe + 1}:
                u.sendto(e131(uni, seq & 0xFF), (ip, SACN_PORT))
        else:
            s.sendto(artdmx(universe, seq & 0xFF or 1), (ip, PORT))
        seq += 1
        time.sleep(1 / 30)
    u.close()


def run(a, expect, s, targets, keep, mine):
    print("\nListening %g s before polling (anything heard now came unasked, or to another program's poll) ..." % a.quiet if a.quiet else "")
    early = collect(s, targets, keep, a.quiet, poll=False) if a.quiet else {}
    print("Polling %s ..." % ", ".join(targets))
    got = collect(s, targets, keep, a.wait)
    if not got:
        print("No ArtPollReply came back. Is the device on this network and set to answer ArtPoll? Quit nouPix if it runs.")
        return 1
    fails = 0
    for key in sorted(got):
        d, src, dst = got[key]
        sent = None
        if a.data and expect in ("artnet", "sacn"):
            sent = False
        r, _ = check(d, src, dst, mine, expect, key in early, sent)
        if a.data and expect in ("artnet", "sacn"):
            n = min(d[173], 4)
            outs = [i for i in range(n) if d[174 + i] & 0x80]
            if outs:
                i = outs[0]
                uni = ((d[18] & 0x7F) << 8) | ((d[19] & 0x0F) << 4) | (d[190 + i] & 0x0F)
                print("Sending 3 s of black on universe %d (%s) to %s, then polling during it ..." % (uni, expect, src))
                import threading
                th = threading.Thread(target=send_black, args=(s, src, uni, expect, 3.0)); th.start()
                time.sleep(1.5)
                during = collect(s, [src], lambda ip: ip == src, 1.2)
                th.join()
                if key in during:
                    r2, _ = check(during[key][0], src, during[key][2], mine, expect, False, True)
                    r.lines.append("  ---- while data was sent")
                    ours = [l for l in r2.lines if "'data being output' while data" in l.split("\n")[0]]
                    r.lines += ours
                    r.fails += sum(1 for l in ours if l.lstrip().startswith("FAIL"))
                else:
                    r.add("WARN", "no reply while data was sent")
        print("=" * 78)
        print("%s  %r  (%s)  bind index %d  expecting %s" % (src, text(d[26:44]), text(d[44:108]), key[1], expect or "either protocol"))
        print("\n".join(r.lines))
        if a.raw:
            for o in range(0, len(d), 16):
                print("  %04x  %s" % (o, " ".join("%02x" % b for b in d[o:o + 16])))
        print("  -> %d FAIL, %d WARN" % (r.fails, r.warns))
        fails += r.fails
    return 1 if fails else 0


def main():
    ap = argparse.ArgumentParser(description="Check a device's ArtPollReply against Art-Net 4.")
    ap.add_argument("--ip", action="append", default=[], help="a device's address (repeatable); only its replies are checked")
    ap.add_argument("--net", help="only the network card(s) whose address starts so (10, 2, 192.168…)")
    ap.add_argument("--expect", choices=["artnet", "sacn", "both"], help="what the device is set to; both: Art-Net, then you switch it to sACN")
    ap.add_argument("--data", action="store_true", help="also send 3 s of black to its first output and check 'data being output'")
    ap.add_argument("--quiet", type=float, default=5.0, help="seconds to listen before polling (default 5; 0 to skip)")
    ap.add_argument("--wait", type=float, default=3.0, help="seconds to wait for replies (default 3)")
    ap.add_argument("--raw", action="store_true", help="print each reply in hex too")
    a = ap.parse_args()
    nets = pd.networks()
    if a.net:
        pre = a.net.rstrip(".") + "."
        nets = [n for n in nets if n["ip"].startswith(pre)]
        if not nets: sys.exit("No network card here has an address starting %s." % pre)
    mine = {n["ip"] for n in pd.networks()} | {"127.0.0.1"}
    targets = list(dict.fromkeys(a.ip or ([n["broadcast"] for n in nets] + ([] if a.net else ["255.255.255.255"]))))
    keep = (lambda ip: ip in a.ip) if a.ip else (lambda ip: not a.net or any(pd.inside(ip, n) for n in nets))
    s = open_socket()
    if a.expect == "both":
        code = run(a, "artnet", s, targets, keep, mine)
        input("\nSwitch the device to sACN, wait until it has restarted, then press Enter ...")
        code |= run(a, "sacn", s, targets, keep, mine)
    else:
        code = run(a, a.expect, s, targets, keep, mine)
    print("\n" + ("Something above is against Art-Net 4 (FAIL)." if code else "Nothing against Art-Net 4 in what this checks (WARN lines are worth a look)."))
    print("Not checked from here: how it reads ArtSync (watch the lights with nouPix's ArtSync on) and sACN universes above 32767.")
    sys.exit(code)


if __name__ == "__main__":
    main()
