#!/usr/bin/env python3
"""Server side of the bench (runs on the PC): fetch, verify, decrypt, acknowledge.

For the bench the SERVER pulls over SSH (it connects to the board), so the PC needs
no inbound firewall opening. The security checks do not depend on push vs pull.

Every cycle:
  1. ask the board which sealed records / anchors are newer than what we verified
  2. stream new records over SSH (tar) and check each one:
       - sequence continues with no gap
       - prev-hash matches our chain head        (deletion / reordering / splicing)
       - HPKE unwrap + AES-GCM decrypt           (tampering)
  3. check new anchors in order: TPM signature with the ENROLLED key, chain head
     at that seq, counter strictly greater than the last accepted one
                                                 (forgery / rollback / replay)
  4. write the decrypted .ts video under OUT, persist state
  5. acknowledge only up to the newest anchor-verified seq, so the board never
     deletes anything a TPM signature has not vouched for.
On any failure: stop, never acknowledge past it, write ALERT, keep the evidence.

Usage:
  python bb_server.py init     # once: server keypair in D:/dongpyeong_bench/server/keys
  python bb_server.py enrol    # once, after the board is set up: pin its TPM key + counter
  python bb_server.py once     # one fetch-verify-ack cycle
  python bb_server.py run      # loop forever (every BB_INTERVAL seconds)
"""
import hashlib
import json
import os
import subprocess
import sys
import tarfile
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

import cache_lib as cl

HOST = os.environ.get("BB_HOST", "pi5")
DEV = os.environ.get("BB_DEV_ID", "asclab-pi-5")
ROOT = os.environ.get("BB_SERVER_ROOT", "D:/dongpyeong_bench/server")
KEYS = os.path.join(ROOT, "keys")
OUT = os.path.join(ROOT, "video")
STATE = os.path.join(ROOT, "state.json")
ALERTS = os.path.join(ROOT, "alerts.log")
REMOTE = "python3 /home/asclab/bb/bbctl.py"
INTERVAL = int(os.environ.get("BB_INTERVAL", "5"))
BATCH = int(os.environ.get("BB_BATCH", "60"))       # records per tar stream (~2 MB each)
KEEP_HOURS = float(os.environ.get("BB_KEEP_HOURS", "24"))  # decrypted video kept on the PC


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def alert(msg):
    log("ALERT " + msg)
    with open(ALERTS, "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


def ssh(cmd):
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", HOST, cmd],
                       capture_output=True, timeout=600)
    if r.returncode != 0:
        raise ConnectionError(r.stderr.decode(errors="replace").strip()[:300])
    return r.stdout.decode()


def save_state(s):
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(s, f, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, STATE)


def cmd_init():
    os.makedirs(KEYS, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    sk_path = os.path.join(KEYS, "server_sk.raw")
    if os.path.exists(sk_path):
        log("server keypair already exists")
        return
    sk = X25519PrivateKey.generate()
    with open(sk_path, "wb") as f:
        f.write(sk.private_bytes_raw())
    with open(os.path.join(KEYS, "server_pk.raw"), "wb") as f:
        f.write(sk.public_key().public_bytes_raw())
    log(f"created server keypair in {KEYS} (private key never leaves this PC)")


def cmd_enrol():
    pem = ssh("cat /var/lib/bb/sign_pub.pem")
    with open(os.path.join(KEYS, "board_sign_pub.pem"), "w") as f:
        f.write(pem)
    ctr = int(ssh("TPM2TOOLS_TCTI=device:/dev/tpmrm0 tpm2_nvread 0x1500001 "
                  "| od -An -tu8 --endian=big").split()[0])
    if os.path.exists(STATE):
        log(f"state exists; pinned key refreshed, counter now {ctr}")
        return
    save_state({"dev": DEV, "last_seq": 0, "chain": cl.GENESIS.hex(), "last_counter": ctr,
                "anchored_seq": 0, "acked_seq": 0, "records_ok": 0, "anchors_ok": 0,
                "heads": {}, "halted": False})
    log(f"enrolled board {DEV}: TPM signing key pinned, counter baseline {ctr}")


class Server:
    def __init__(self):
        with open(os.path.join(KEYS, "server_sk.raw"), "rb") as f:
            self.sk = X25519PrivateKey.from_private_bytes(f.read())
        with open(os.path.join(KEYS, "board_sign_pub.pem"), "rb") as f:
            self.sign_pub = serialization.load_pem_public_key(f.read())
        with open(STATE) as f:
            self.s = json.load(f)

    # ---------------------------------------------------------------- records
    def check_record(self, seq, raw):
        s = self.s
        if seq != s["last_seq"] + 1:
            return f"sequence gap: expected {s['last_seq'] + 1}, got {seq}"
        try:
            header, body = cl.parse_segment(raw)
        except Exception as e:
            return f"record {seq}: unparseable ({e})"
        if header.get("seq") != seq or header.get("dev") != s["dev"]:
            return f"record {seq}: header does not match (seq/device)"
        if header["prev"] != s["chain"]:
            return f"record {seq}: chain break (prev-hash does not match)"
        try:
            plain = cl.open_segment(self.sk, header, body)
        except Exception as e:
            return f"record {seq}: decrypt/auth failed ({type(e).__name__})"
        t = time.localtime(header["ts_ns"] / 1e9)
        d = os.path.join(OUT, time.strftime("%Y-%m-%d", t))
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, f"{time.strftime('%H%M%S', t)}_seq{seq:09d}.ts"), "wb") as f:
            f.write(plain)
        s["chain"] = hashlib.sha256(bytes.fromhex(header["prev"]) + raw).hexdigest()
        s["last_seq"] = seq
        s["records_ok"] += 1
        s["heads"][str(seq)] = s["chain"]
        return None

    # ---------------------------------------------------------------- anchors
    def check_anchor(self, upto, raw):
        s = self.s
        a = json.loads(raw)
        payload = a["payload"].encode()
        meta = json.loads(payload)
        try:
            self.sign_pub.verify(bytes.fromhex(a["sig"]), payload, ec.ECDSA(hashes.SHA256()))
        except InvalidSignature:
            return f"anchor {upto}: TPM signature invalid"
        if meta.get("upto_seq") != upto or meta.get("dev") != s["dev"]:
            return f"anchor {upto}: payload does not match (seq/device)"
        if s["heads"].get(str(upto)) != meta["chain"]:
            return f"anchor {upto}: chain head mismatch"
        if meta["counter"] <= s["last_counter"]:
            return f"anchor {upto}: counter {meta['counter']} <= {s['last_counter']} (rollback/replay)"
        s["last_counter"] = meta["counter"]
        s["anchored_seq"] = upto
        s["anchors_ok"] += 1
        s["heads"] = {k: v for k, v in s["heads"].items() if int(k) > upto}
        if meta.get("dropped_total", 0):
            alert(f"board reports {meta['dropped_total']} segment(s) dropped because its buffer was full")
        return None

    # ---------------------------------------------------------------- cycle
    def cycle(self):
        s = self.s
        if s.get("halted"):
            log("halted after a verification failure - see alerts.log; not fetching")
            return
        info = json.loads(ssh(f"{REMOTE} list {s['last_seq']} {s['anchored_seq']}"))
        segs = [q for q, _ in info["segs"]]
        t0, nbytes, new = time.perf_counter(), 0, 0
        if segs:
            lo, hi = s["last_seq"] + 1, max(segs)
            for blo in range(lo, hi + 1, BATCH):
                bhi = min(hi, blo + BATCH - 1)
                p = subprocess.Popen(["ssh", "-o", "BatchMode=yes", HOST, f"{REMOTE} tar {blo} {bhi}"],
                                     stdout=subprocess.PIPE)
                items = {}
                try:
                    with tarfile.open(fileobj=p.stdout, mode="r|") as tar:
                        for m in tar:
                            items[m.name] = tar.extractfile(m).read()
                except (tarfile.TarError, EOFError, OSError) as e:
                    p.kill()
                    raise ConnectionError(f"transfer cut mid-stream ({type(e).__name__})")
                if p.wait() != 0:
                    raise ConnectionError("transfer cut (ssh exited non-zero)")
                for q in range(blo, bhi + 1):
                    raw = items.get(f"seg_{q:09d}.bin")
                    if raw is None:
                        return self.fail(f"record {q} expected but not delivered (deleted?)")
                    nbytes += len(raw)
                    err = self.check_record(q, raw)
                    if err:
                        return self.fail(err)
                    new += 1
                save_state(s)
        ancs = [q for q in info["anchors"] if q <= s["last_seq"]]
        if ancs:
            for a in json.loads(ssh(f"{REMOTE} anchors {min(ancs)} {max(ancs)}")):
                err = self.check_anchor(a["upto"], a["raw"])
                if err:
                    return self.fail(err)
            save_state(s)
        if s["anchored_seq"] > s["acked_seq"]:
            s["acked_seq"] = json.loads(ssh(f"{REMOTE} ack {s['anchored_seq']}"))["acked_seq"]
            save_state(s)
        if new or ancs:
            log(f"verified {new} record(s) {nbytes / 1e6:.1f} MB, {len(ancs)} anchor(s) in "
                f"{time.perf_counter() - t0:.1f}s | seq={s['last_seq']} anchored={s['anchored_seq']} "
                f"acked={s['acked_seq']} counter={s['last_counter']}")
        else:
            log(f"up to date | seq={s['last_seq']} anchored={s['anchored_seq']} acked={s['acked_seq']}")

    def fail(self, err):
        self.s["halted"] = True
        save_state(self.s)
        alert(err + " - verification stopped, nothing past this point is acknowledged")


def prune_video():
    """Bench only: keep decrypted video for KEEP_HOURS (4 Mbps is ~43 GB a day)."""
    cutoff, removed = time.time() - KEEP_HOURS * 3600, 0
    for day in os.listdir(OUT):
        d = os.path.join(OUT, day)
        if not os.path.isdir(d):
            continue
        for name in os.listdir(d):
            p = os.path.join(d, name)
            if name.endswith(".ts") and os.path.getmtime(p) < cutoff:
                os.remove(p)
                removed += 1
        if not os.listdir(d):
            os.rmdir(d)
    if removed:
        log(f"pruned {removed} decrypted file(s) older than {KEEP_HOURS:g} h")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "init":
        cmd_init()
    elif cmd == "enrol":
        cmd_enrol()
    elif cmd in ("once", "run"):
        srv = Server()
        last_prune = 0.0
        while True:
            try:
                srv.cycle()
            except (ConnectionError, subprocess.TimeoutExpired, OSError, tarfile.TarError) as e:
                log(f"board unreachable or transfer cut ({type(e).__name__}) - will retry")
            if time.time() - last_prune > 600:
                prune_video()
                last_prune = time.time()
            if cmd == "once":
                break
            time.sleep(INTERVAL)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
