#!/usr/bin/env python3
"""Device side: buffer video segments while the uplink is down.

Run on the Pi. Holds only the server's PUBLIC key, so it cannot read back
anything it has written.
"""
import argparse
import hashlib
import json
import os
import time
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey

import cache_lib as cl

STATE = "cache_state.json"


def load_state(cache_dir):
    p = os.path.join(cache_dir, STATE)
    if os.path.exists(p):
        with open(p) as f:
            s = json.load(f)
        return s["seq"], bytes.fromhex(s["chain"])
    return 0, cl.GENESIS


def save_state(cache_dir, seq, chain):
    with open(os.path.join(cache_dir, STATE), "w") as f:
        json.dump({"seq": seq, "chain": chain.hex()}, f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pubkey", required=True)
    ap.add_argument("--cache-dir", required=True)
    ap.add_argument("--device-id", default="asclab-pi-4")
    ap.add_argument("--segments", type=int, default=20)
    ap.add_argument("--segment-bytes", type=int, default=1_000_000,
                    help="8 Mbps for 1 s is 1 MB")
    ap.add_argument("--anchor-every", type=int, default=5)
    ap.add_argument("--tpm-dir", default=".")
    args = ap.parse_args()

    os.makedirs(args.cache_dir, exist_ok=True)
    with open(args.pubkey, "rb") as f:
        pk_r = X25519PublicKey.from_public_bytes(f.read())

    tpm = cl.Tpm(args.tpm_dir)
    seq, chain = load_state(args.cache_dir)
    t_enc = t_sign = 0.0
    total_bytes = 0

    print(f"device   : {args.device_id}")
    print(f"cache    : {args.cache_dir}")
    print(f"segments : {args.segments} x {args.segment_bytes} bytes")
    print(f"anchor   : every {args.anchor_every} segments\n")

    for _ in range(args.segments):
        seq += 1
        ts = time.time_ns()
        frame = os.urandom(args.segment_bytes)          # stand-in for H.264 data

        t0 = time.perf_counter()
        record, chain = cl.seal_segment(pk_r, args.device_id, seq, ts, chain, frame)
        t_enc += time.perf_counter() - t0
        total_bytes += len(frame)

        with open(os.path.join(args.cache_dir, f"seg_{seq:06d}.bin"), "wb") as f:
            f.write(record)

        if seq % args.anchor_every == 0:
            t0 = time.perf_counter()
            counter = tpm.counter()
            payload = cl.anchor_payload(args.device_id, seq, chain, counter)
            sig = tpm.sign_digest(hashlib.sha256(payload).digest())
            t_sign += time.perf_counter() - t0
            with open(os.path.join(args.cache_dir, f"anchor_{seq:06d}.json"), "w") as f:
                json.dump({"payload": payload.decode(), "sig": sig.hex()}, f)
            print(f"  seq {seq:>4}  chain {chain.hex()[:16]}...  counter {counter}  anchor signed")

    save_state(args.cache_dir, seq, chain)
    mb = total_bytes / 1e6
    print(f"\nencrypted {mb:.1f} MB in {t_enc:.2f}s  ->  {mb/t_enc:.1f} MB/s "
          f"({mb*8/t_enc:.1f} Mbps of camera stream)")
    print(f"TPM anchors: {args.segments // args.anchor_every} in {t_sign:.2f}s "
          f"({t_sign/max(1, args.segments//args.anchor_every)*1000:.0f} ms each)")
    print(f"chain head : {chain.hex()}")


if __name__ == "__main__":
    main()
