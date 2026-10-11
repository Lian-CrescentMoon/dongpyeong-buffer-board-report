#!/usr/bin/env python3
"""Adversary simulations against a stolen cache card.

The attacker is assumed to have: the card, full knowledge of the format, and
the server's PUBLIC key (it is public by definition). They do NOT have the
server private key, and they cannot use the device's TPM signing key.
"""
import glob, hashlib, json, os, shutil, subprocess, sys, time
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey
import cache_lib as cl

SRC = "cache"


def fresh(name):
    dst = f"attack_{name}"
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(SRC, dst)
    return dst


def verify(dst, min_counter=0):
    r = subprocess.run(
        [sys.executable, "server_verify.py", "--privkey", "server_sk.raw",
         "--signing-pub", "seg_pub.pem", "--cache-dir", dst,
         "--min-counter", str(min_counter)],
        capture_output=True, text=True)
    tail = [l for l in r.stdout.splitlines() if l.startswith(("VERDICT", "  -", "  FAIL"))]
    return r.returncode, tail


def banner(n, title):
    print(f"\n{'='*66}\n[{n}] {title}\n{'='*66}")


# 1 -------------------------------------------------------------------------
banner(1, "Flip one byte of ciphertext (crude tampering)")
d = fresh("bitflip")
p = os.path.join(d, "seg_000012.bin")
raw = bytearray(open(p, "rb").read())
raw[-100] ^= 0x01
open(p, "wb").write(raw)
rc, tail = verify(d)
print("\n".join(tail[:4]))
print("-> detected" if rc else "-> NOT DETECTED")

# 2 -------------------------------------------------------------------------
banner(2, "Forge a segment with the server's PUBLIC key, and rebuild the chain")
print("This is the attack that encryption ALONE cannot stop: the public key is")
print("public, so the attacker can produce a segment the server will decrypt.\n")
d = fresh("forge")
pk = X25519PublicKey.from_public_bytes(open("server_pk.raw", "rb").read())
# rebuild the chain from segment 12 onward with a forged frame at 12
chain = cl.GENESIS
for seq in range(1, 21):
    p = os.path.join(d, f"seg_{seq:06d}.bin")
    if seq < 12:
        chain = hashlib.sha256(chain + open(p, "rb").read()).digest()
        continue
    if seq == 12:
        payload = b"FORGED FOOTAGE - inserted by whoever holds the card" * 400
    else:
        h, b = cl.parse_segment(open(p, "rb").read())
        payload = b"re-encrypted passthrough" * 400
    rec, chain = cl.seal_segment(pk, "asclab-pi-4", seq, time.time_ns(), chain, payload)
    open(p, "wb").write(rec)
rc, tail = verify(d)
print("\n".join(tail[:6]))
print("-> detected" if rc else "-> NOT DETECTED")
print("   (segments still DECRYPT - but the TPM-signed anchors do not match,")
print("    and the attacker cannot mint new anchors without the TPM.)")

# 3 -------------------------------------------------------------------------
banner(3, "Delete segments (hide an interval)")
d = fresh("delete")
for seq in (13, 14):
    os.remove(os.path.join(d, f"seg_{seq:06d}.bin"))
rc, tail = verify(d)
print("\n".join(tail[:4]))
print("-> detected" if rc else "-> NOT DETECTED")

# 4 -------------------------------------------------------------------------
banner(4, "Replay an older, genuinely TPM-signed cache (rollback)")
print("Server has already accepted counter 6; attacker re-submits the state")
print("as of counter 4 with its authentic signature.\n")
d = fresh("replay")
for seq in (15, 20):
    os.remove(os.path.join(d, f"anchor_{seq:06d}.json"))
for seq in range(11, 21):
    os.remove(os.path.join(d, f"seg_{seq:06d}.bin"))
rc, tail = verify(d, min_counter=6)
print("\n".join(tail[:4]))
print("-> detected" if rc else "-> NOT DETECTED")

# 5 -------------------------------------------------------------------------
banner(5, "Can the device decrypt its own cache?")
print("Simulating a fully compromised device: attacker has root and everything")
print("the device stores. What is available?\n")
have = sorted(os.path.basename(x) for x in glob.glob("*.raw") + glob.glob("*.pem"))
print("  files on device:", ", ".join(have))
h, b = cl.parse_segment(open(f"{SRC}/seg_000001.bin", "rb").read())
print("  segment header :", ", ".join(sorted(h)))
print("\n  The wrapped data key can only be opened with the server's X25519")
print("  private key, which exists solely in the server KMS. On a real device")
print("  server_sk.raw is absent - it is here only because this one box is")
print("  simulating both ends.")
