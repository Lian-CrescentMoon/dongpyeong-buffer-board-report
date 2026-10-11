#!/usr/bin/env python3
"""Pi 5 buffer board - sealer daemon (bench v1).

Takes the 4-second camera segments that bb-recorder writes to RAM (/run/bb/stage),
and for each one:
  1. encrypts it with a fresh data key wrapped to the SERVER public key
     (cache_lib.seal_segment, validated on real TPM hardware 2026-08-15),
  2. links it into the SHA-256 hash chain,
  3. writes the record to the SD buffer crash-safely (tmp + fsync + rename),
  4. deletes the plaintext from RAM.
Every ANCHOR seconds the chain head is signed inside the TPM together with a
TPM NV monotonic counter value (anti-rollback).

Retention (design decision DM1, 2026-10-06, "safety first"): a record is deleted
only when BOTH hold - it is older than WINDOW seconds AND the server has
acknowledged it. Unacknowledged records are never deleted.
If the disk gets too full, new segments are dropped (oldest evidence is kept)
and the drop count is carried, signed, in the next anchor. (Open decision D6.)
"""
import glob
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey

import cache_lib as cl

ENV = os.environ.get
DEV_ID = ENV("BB_DEV_ID", "asclab-pi-5")
STAGE = ENV("BB_STAGE", "/run/bb/stage")
BUF = ENV("BB_BUF", "/var/lib/bb/buf")
STATE = ENV("BB_STATE", "/var/lib/bb/state.json")
ACK = ENV("BB_ACK", "/var/lib/bb/ack.json")
STATUS = ENV("BB_STATUS", "/run/bb/status.json")
PUBKEY = ENV("BB_SERVER_PK", "/etc/bb/server_pk.raw")
SIGN_HANDLE = ENV("BB_SIGN_HANDLE", "0x81000002")
NV_INDEX = ENV("BB_NV", "0x1500001")
WINDOW = int(ENV("BB_WINDOW_SEC", "300"))
ANCHOR_EVERY = int(ENV("BB_ANCHOR_SEC", "60"))
MIN_FREE = int(ENV("BB_MIN_FREE_MB", "2048")) * 1024 * 1024
SETTLE = float(ENV("BB_SETTLE_SEC", "10"))
TPM_TMP = ENV("BB_TPM_TMP", "/run/bb")

SEG_RE = re.compile(r"seg_(\d{9})\.bin$")
ANC_RE = re.compile(r"anchor_(\d{9})\.json$")
STAGE_RE = re.compile(r"seg_(\d{8}-\d{6})\.ts$")

RUNNING = True


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def fsync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_write(path, data: bytes):
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    fsync_dir(os.path.dirname(path))


def anchor_payload_v2(seq, chain, counter, ts_ns, dropped_total) -> bytes:
    """cache_lib.anchor_payload plus signed wall-clock time and drop count."""
    return json.dumps({
        "dev": DEV_ID, "upto_seq": seq, "chain": chain.hex(), "counter": counter,
        "ts_ns": ts_ns, "dropped_total": dropped_total, "v": 2,
    }, separators=(",", ":"), sort_keys=True).encode()


class Tpm:
    """tpm2-tools wrapper using a PERSISTENT unrestricted signing key."""

    def __init__(self):
        self.env = dict(os.environ, TPM2TOOLS_TCTI="device:/dev/tpmrm0")

    def _run(self, *args):
        return subprocess.run(args, env=self.env, capture_output=True, check=True)

    def counter_next(self) -> int:
        self._run("tpm2_nvincrement", NV_INDEX)
        out = self._run("tpm2_nvread", NV_INDEX).stdout
        return int.from_bytes(out[:8], "big")

    def sign_digest(self, digest: bytes) -> bytes:
        d = os.path.join(TPM_TMP, "_anchor_digest.bin")
        s = os.path.join(TPM_TMP, "_anchor_sig.bin")
        with open(d, "wb") as f:
            f.write(digest)
        self._run("tpm2_sign", "-c", SIGN_HANDLE, "-g", "sha256", "-d",
                  "-f", "plain", "-o", s, d)
        with open(s, "rb") as f:
            return f.read()


class Sealer:
    def __init__(self):
        with open(PUBKEY, "rb") as f:
            self.pk = X25519PublicKey.from_public_bytes(f.read())
        self.tpm = Tpm()
        os.makedirs(BUF, exist_ok=True)
        for t in glob.glob(os.path.join(BUF, "*.tmp")):
            os.unlink(t)  # half-written file from a crash; never renamed, never counted
        self.seq, self.chain, self.last_anchor_seq, self.dropped = self._load_state()
        self.last_anchor_t = 0.0
        self.last_retention_t = 0.0
        self.sealed_since_start = 0
        log(f"start dev={DEV_ID} seq={self.seq} chain={self.chain.hex()[:16]} "
            f"last_anchor={self.last_anchor_seq} window={WINDOW}s anchor={ANCHOR_EVERY}s")

    # -------------------------------------------------------------- state
    def _load_state(self):
        seq, chain, last_anchor, dropped = 0, cl.GENESIS, 0, 0
        if os.path.exists(STATE):
            with open(STATE) as f:
                s = json.load(f)
            seq, chain = s["seq"], bytes.fromhex(s["chain"])
            last_anchor, dropped = s.get("last_anchor_seq", 0), s.get("dropped_total", 0)
        # the buffer itself is the source of truth if the state file lags a crash
        recs = sorted(self._records())
        if recs and recs[-1][0] > seq:
            top_seq, top_path = recs[-1]
            raw = open(top_path, "rb").read()
            header, _ = cl.parse_segment(raw)
            seq = top_seq
            chain = hashlib.sha256(bytes.fromhex(header["prev"]) + raw).digest()
            log(f"state lagged the buffer; resumed from record {seq}")
        return seq, chain, last_anchor, dropped

    def _save_state(self):
        atomic_write(STATE, json.dumps({
            "seq": self.seq, "chain": self.chain.hex(),
            "last_anchor_seq": self.last_anchor_seq, "dropped_total": self.dropped,
        }).encode())

    def _records(self):
        out = []
        for p in glob.glob(os.path.join(BUF, "seg_*.bin")):
            m = SEG_RE.search(p)
            if m:
                out.append((int(m.group(1)), p))
        return out

    def _acked(self) -> int:
        try:
            with open(ACK) as f:
                return int(json.load(f)["acked_seq"])
        except (OSError, ValueError, KeyError):
            return 0

    # -------------------------------------------------------------- sealing
    def _complete_stage_files(self):
        files = sorted(p for p in glob.glob(os.path.join(STAGE, "seg_*.ts")) if STAGE_RE.search(p))
        if not files:
            return []
        done = files[:-1]
        newest = files[-1]
        try:
            if time.time() - os.stat(newest).st_mtime > SETTLE:
                done.append(newest)  # recorder stopped; its last file is closed
        except FileNotFoundError:
            pass
        return done

    @staticmethod
    def _start_ns(path):
        m = STAGE_RE.search(path)
        try:
            return int(time.mktime(time.strptime(m.group(1), "%Y%m%d-%H%M%S"))) * 1_000_000_000
        except (AttributeError, ValueError):
            return os.stat(path).st_mtime_ns

    def seal_one(self, path):
        size = os.path.getsize(path)
        if size == 0:
            os.unlink(path)
            return
        if shutil.disk_usage(BUF).free < MIN_FREE:
            self.dropped += 1
            os.unlink(path)
            self._save_state()
            log(f"CRITICAL buffer full: dropped newest segment {os.path.basename(path)} "
                f"(dropped_total={self.dropped})")
            return
        with open(path, "rb") as f:
            plain = f.read()
        seq = self.seq + 1
        record, chain = cl.seal_segment(self.pk, DEV_ID, seq, self._start_ns(path), self.chain, plain)
        del plain
        atomic_write(os.path.join(BUF, f"seg_{seq:09d}.bin"), record)
        self.seq, self.chain = seq, chain
        self._save_state()
        os.unlink(path)  # plaintext leaves RAM only after the sealed copy is durable
        self.sealed_since_start += 1

    # -------------------------------------------------------------- anchors
    def anchor(self, force=False):
        if self.seq <= self.last_anchor_seq:
            return
        if not force and time.time() - self.last_anchor_t < ANCHOR_EVERY:
            return
        t0 = time.perf_counter()
        counter = self.tpm.counter_next()
        payload = anchor_payload_v2(self.seq, self.chain, counter, time.time_ns(), self.dropped)
        sig = self.tpm.sign_digest(hashlib.sha256(payload).digest())
        atomic_write(os.path.join(BUF, f"anchor_{self.seq:09d}.json"),
                     json.dumps({"payload": payload.decode(), "sig": sig.hex()}).encode())
        self.last_anchor_seq = self.seq
        self.last_anchor_t = time.time()
        self._save_state()
        log(f"anchor upto_seq={self.seq} counter={counter} "
            f"tpm={1000 * (time.perf_counter() - t0):.0f}ms")

    # -------------------------------------------------------------- retention
    def retention(self):
        if time.time() - self.last_retention_t < 5:
            return
        self.last_retention_t = time.time()
        acked, now, removed = self._acked(), time.time(), 0
        for seq, p in self._records():
            try:
                if seq <= acked and now - os.stat(p).st_mtime > WINDOW:
                    os.unlink(p)
                    removed += 1
            except FileNotFoundError:
                pass
        anchors = []
        for p in glob.glob(os.path.join(BUF, "anchor_*.json")):
            m = ANC_RE.search(p)
            if m:
                anchors.append((int(m.group(1)), p))
        anchors.sort()
        for upto, p in anchors[:-1]:  # always keep the newest anchor
            try:
                if upto <= acked and now - os.stat(p).st_mtime > WINDOW:
                    os.unlink(p)
            except FileNotFoundError:
                pass
        if removed:
            fsync_dir(BUF)

    # -------------------------------------------------------------- status
    def status(self):
        recs = self._records()
        nbytes = 0
        for _, p in recs:
            try:
                nbytes += os.path.getsize(p)
            except FileNotFoundError:
                pass
        st = {
            "time": time.strftime("%Y-%m-%d %H:%M:%S"), "dev": DEV_ID,
            "seq": self.seq, "acked_seq": self._acked(),
            "buffered_records": len(recs), "buffered_mb": round(nbytes / 1e6, 1),
            "unacked_records": sum(1 for s, _ in recs if s > self._acked()),
            "last_anchor_seq": self.last_anchor_seq, "dropped_total": self.dropped,
            "stage_files": len(glob.glob(os.path.join(STAGE, "seg_*.ts"))),
            "free_gb": round(shutil.disk_usage(BUF).free / 1e9, 1),
            "sealed_since_start": self.sealed_since_start,
        }
        tmp = STATUS + ".tmp"
        with open(tmp, "w") as f:
            json.dump(st, f)
        os.replace(tmp, STATUS)

    def run(self):
        while RUNNING:
            for p in self._complete_stage_files():
                self.seal_one(p)
            self.anchor()
            self.retention()
            self.status()
            time.sleep(0.5)
        for p in self._complete_stage_files():
            self.seal_one(p)
        self.anchor(force=True)
        self.status()
        log("stopped cleanly")


def _stop(signum, frame):
    global RUNNING
    RUNNING = False


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    try:
        Sealer().run()
    except Exception as e:  # let systemd restart us, but leave a clear line in the journal
        log(f"FATAL {type(e).__name__}: {e}")
        sys.exit(1)
