#!/usr/bin/env python3
"""Server side: decrypt an uploaded cache and prove it was not tampered with.

Holds the private key (in production: inside an HSM/KMS, never on disk) and the
device's TPM signing public key from enrolment.
"""
import argparse
import glob
import hashlib
import json
import os
import sys
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.exceptions import InvalidSignature

import cache_lib as cl

OK, BAD = "  OK   ", "  FAIL "


def verify_anchor_sig(pub, payload: bytes, sig: bytes) -> bool:
    """`tpm2_sign -f plain` emits a DER-encoded ECDSA signature (verified on
    hardware: it starts with 0x30), so it feeds straight into verify()."""
    try:
        pub.verify(sig, payload, ec.ECDSA(hashes.SHA256()))
        return True
    except InvalidSignature:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--privkey", required=True)
    ap.add_argument("--signing-pub", required=True, help="device TPM signing key, PEM")
    ap.add_argument("--cache-dir", required=True)
    ap.add_argument("--min-counter", type=int, default=0,
                    help="highest counter value the server has already accepted")
    ap.add_argument("--out-dir")
    args = ap.parse_args()

    with open(args.privkey, "rb") as f:
        sk_r = X25519PrivateKey.from_private_bytes(f.read())
    with open(args.signing_pub, "rb") as f:
        sign_pub = serialization.load_pem_public_key(f.read())

    seg_paths = sorted(glob.glob(os.path.join(args.cache_dir, "seg_*.bin")))
    anchors = {}
    for p in sorted(glob.glob(os.path.join(args.cache_dir, "anchor_*.json"))):
        with open(p) as f:
            a = json.load(f)
        anchors[json.loads(a["payload"])["upto_seq"]] = a

    print(f"segments found : {len(seg_paths)}")
    print(f"anchors found  : {len(anchors)}\n")

    chain = cl.GENESIS
    expected_seq = None
    failures = []
    decrypted = 0

    for p in seg_paths:
        raw = open(p, "rb").read()
        name = os.path.basename(p)
        try:
            header, body = cl.parse_segment(raw)
        except Exception as e:
            failures.append(f"{name}: unparseable ({e})")
            print(BAD, name, "unparseable")
            continue

        seq = header["seq"]
        if expected_seq is None:
            expected_seq = seq
        elif seq != expected_seq:
            failures.append(f"gap: expected seq {expected_seq}, found {seq}")
            print(BAD, name, f"SEQUENCE GAP (expected {expected_seq})")
            expected_seq = seq
        expected_seq += 1

        if bytes.fromhex(header["prev"]) != chain:
            failures.append(f"{name}: chain break")
            print(BAD, name, "CHAIN BREAK - previous hash does not match")
            chain = hashlib.sha256(bytes.fromhex(header["prev"]) + raw).digest()
            continue

        try:
            plain = cl.open_segment(sk_r, header, body)
            decrypted += 1
            if args.out_dir:
                os.makedirs(args.out_dir, exist_ok=True)
                with open(os.path.join(args.out_dir, f"seg_{seq:06d}.raw"), "wb") as f:
                    f.write(plain)
        except Exception as e:
            failures.append(f"{name}: decrypt/auth failed ({type(e).__name__})")
            print(BAD, name, f"DECRYPT/AUTH FAILED ({type(e).__name__})")
            chain = hashlib.sha256(bytes.fromhex(header["prev"]) + raw).digest()
            continue

        chain = hashlib.sha256(bytes.fromhex(header["prev"]) + raw).digest()

        if seq in anchors:
            a = anchors[seq]
            payload = a["payload"].encode()
            meta = json.loads(a["payload"])
            sig_ok = verify_anchor_sig(sign_pub, payload, bytes.fromhex(a["sig"]))
            chain_ok = meta["chain"] == chain.hex()
            ctr_ok = meta["counter"] > args.min_counter
            tag = OK if (sig_ok and chain_ok and ctr_ok) else BAD
            print(tag, f"anchor@{seq:<5} sig={'ok' if sig_ok else 'BAD'} "
                       f"chain={'ok' if chain_ok else 'MISMATCH'} "
                       f"counter={meta['counter']}{'' if ctr_ok else ' <= REPLAY'}")
            if not sig_ok:
                failures.append(f"anchor {seq}: bad TPM signature")
            if not chain_ok:
                failures.append(f"anchor {seq}: chain head mismatch")
            if not ctr_ok:
                failures.append(f"anchor {seq}: counter rollback")

    print(f"\ndecrypted {decrypted}/{len(seg_paths)} segments")
    if failures:
        print(f"\nVERDICT: REJECTED - {len(failures)} problem(s)")
        for f_ in failures:
            print("  -", f_)
        sys.exit(1)
    print("\nVERDICT: ACCEPTED - every segment decrypts, chain is intact, "
          "anchors are TPM-signed, counter moves forward")


if __name__ == "__main__":
    main()
