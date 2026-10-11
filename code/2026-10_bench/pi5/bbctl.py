#!/usr/bin/env python3
"""bbctl - the server's window into the buffer board (bench v1).

The server (PC) runs these over SSH:
  bbctl.py list AFTER_SEQ AFTER_ANCHOR
        JSON: sealed record seqs > AFTER_SEQ and anchor seqs > AFTER_ANCHOR
  bbctl.py tar FROM TO         tar stream (stdout) of sealed records FROM..TO
  bbctl.py anchors FROM TO     JSON list of anchors with FROM <= upto_seq <= TO
  bbctl.py ack SEQ             the server has verified everything up to SEQ
  bbctl.py status              the sealer's live status JSON

Ack only ever moves forward. The sealer deletes a record only when it is older
than the retention window AND acknowledged (design decision DM1).
"""
import glob
import json
import os
import re
import sys
import tarfile

BUF = os.environ.get("BB_BUF", "/var/lib/bb/buf")
ACK = os.environ.get("BB_ACK", "/var/lib/bb/ack.json")
STATUS = os.environ.get("BB_STATUS", "/run/bb/status.json")
SEG_RE = re.compile(r"seg_(\d{9})\.bin$")
ANC_RE = re.compile(r"anchor_(\d{9})\.json$")


def scan(pattern, rx):
    out = []
    for p in glob.glob(os.path.join(BUF, pattern)):
        m = rx.search(p)
        if m:
            out.append((int(m.group(1)), p))
    return sorted(out)


def read_ack():
    try:
        with open(ACK) as f:
            return int(json.load(f)["acked_seq"])
    except (OSError, ValueError, KeyError):
        return 0


def cmd_list(after_seq, after_anchor):
    segs = [(s, os.path.getsize(p)) for s, p in scan("seg_*.bin", SEG_RE) if s > after_seq]
    ancs = [s for s, _ in scan("anchor_*.json", ANC_RE) if s > after_anchor]
    print(json.dumps({"segs": segs, "anchors": ancs, "acked_seq": read_ack()}))


def cmd_tar(lo, hi):
    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as tar:
        for s, p in scan("seg_*.bin", SEG_RE):
            if lo <= s <= hi:
                tar.add(p, arcname=os.path.basename(p))


def cmd_anchors(lo, hi):
    out = []
    for s, p in scan("anchor_*.json", ANC_RE):
        if lo <= s <= hi:
            with open(p) as f:
                out.append({"upto": s, "raw": f.read()})
    print(json.dumps(out))


def cmd_ack(seq):
    seq = max(seq, read_ack())
    tmp = ACK + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"acked_seq": seq}, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, ACK)
    print(json.dumps({"acked_seq": seq}))


def cmd_status():
    with open(STATUS) as f:
        print(f.read())


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    if a[0] == "list" and len(a) == 3:
        cmd_list(int(a[1]), int(a[2]))
    elif a[0] == "tar" and len(a) == 3:
        cmd_tar(int(a[1]), int(a[2]))
    elif a[0] == "anchors" and len(a) == 3:
        cmd_anchors(int(a[1]), int(a[2]))
    elif a[0] == "ack" and len(a) == 2:
        cmd_ack(int(a[1]))
    elif a[0] == "status":
        cmd_status()
    else:
        sys.exit(__doc__)
