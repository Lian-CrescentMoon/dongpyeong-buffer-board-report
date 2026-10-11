"""
Shared record format for the CCTV edge cache.

Design goal: the device can WRITE the cache but can never READ it back.
Each segment gets a fresh data key that is wrapped to the SERVER's public key.
The device holds only the public key, so a stolen device yields ciphertext only.

Integrity is separate from confidentiality: encryption alone does not stop an
attacker from writing their own well-formed segments, because the server public
key is public. So every segment is linked into a SHA-256 hash chain, and the
chain head is periodically signed by a key that lives inside the TPM, together
with a TPM NV monotonic counter value that makes rollback detectable.
"""
import json
import os
import struct
import hashlib
import subprocess
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import hpke_min

MAGIC = b"CCTVSEG1"
GENESIS = b"\x00" * 32


def canonical_aad(device_id: str, seq: int, ts_ns: int, prev_hash: bytes) -> bytes:
    """Context bound into BOTH the AEAD and the HPKE info string.

    Binding these four fields is what stops header swapping and splicing:
    a segment cannot be moved to another position, another time, or another
    device without breaking authentication.
    """
    return json.dumps(
        {"dev": device_id, "seq": seq, "ts_ns": ts_ns, "prev": prev_hash.hex()},
        separators=(",", ":"), sort_keys=True,
    ).encode()


def seal_segment(pk_r: X25519PublicKey, device_id: str, seq: int, ts_ns: int,
                 prev_hash: bytes, plaintext: bytes):
    """Returns (record_bytes, this_hash)."""
    aad = canonical_aad(device_id, seq, ts_ns, prev_hash)

    dek = os.urandom(32)
    nonce = os.urandom(12)
    body = AESGCM(dek).encrypt(nonce, plaintext, aad)

    # wrap the data key to the server; the device never keeps it
    enc, wrapped = hpke_min.seal(pk_r, info=aad, aad=aad, plaintext=dek)
    del dek

    header = json.dumps({
        "dev": device_id, "seq": seq, "ts_ns": ts_ns,
        "prev": prev_hash.hex(), "nonce": nonce.hex(),
        "enc": enc.hex(), "wrapped": wrapped.hex(),
    }, separators=(",", ":"), sort_keys=True).encode()

    record = MAGIC + struct.pack(">I", len(header)) + header + struct.pack(">I", len(body)) + body
    this_hash = hashlib.sha256(prev_hash + record).digest()
    return record, this_hash


def parse_segment(record: bytes):
    if record[:8] != MAGIC:
        raise ValueError("bad magic")
    (hlen,) = struct.unpack(">I", record[8:12])
    header = json.loads(record[12:12 + hlen])
    off = 12 + hlen
    (blen,) = struct.unpack(">I", record[off:off + 4])
    body = record[off + 4:off + 4 + blen]
    if len(body) != blen:
        raise ValueError("truncated body")
    return header, body


def open_segment(sk_r, header, body) -> bytes:
    """Server side only: unwrap the data key, then decrypt."""
    prev = bytes.fromhex(header["prev"])
    aad = canonical_aad(header["dev"], header["seq"], header["ts_ns"], prev)
    dek = hpke_min.open_(
        sk_r, bytes.fromhex(header["enc"]), info=aad, aad=aad,
        ciphertext=bytes.fromhex(header["wrapped"]),
    )
    return AESGCM(dek).decrypt(bytes.fromhex(header["nonce"]), body, aad)


# ---------------------------------------------------------------- TPM helpers

class Tpm:
    """Thin wrapper over tpm2-tools. A production agent would use ESAPI directly."""

    def __init__(self, workdir, ctx="seg.ctx", nv_index="0x1500001"):
        self.workdir = workdir
        self.ctx = ctx
        self.nv_index = nv_index
        self.env = dict(os.environ, TPM2TOOLS_TCTI="device:/dev/tpmrm0")

    def _run(self, *args, **kw):
        return subprocess.run(args, cwd=self.workdir, env=self.env,
                              capture_output=True, check=True, **kw)

    def counter(self) -> int:
        self._run("tpm2_nvincrement", self.nv_index)
        out = self._run("tpm2_nvread", self.nv_index).stdout
        return int.from_bytes(out[:8], "big")

    def counter_peek(self) -> int:
        out = self._run("tpm2_nvread", self.nv_index).stdout
        return int.from_bytes(out[:8], "big")

    def sign_digest(self, digest: bytes) -> bytes:
        """Sign an externally computed digest. Requires an UNRESTRICTED key."""
        dpath = os.path.join(self.workdir, "_d.bin")
        spath = os.path.join(self.workdir, "_s.bin")
        with open(dpath, "wb") as f:
            f.write(digest)
        self._run("tpm2_sign", "-c", self.ctx, "-d", "-g", "sha256",
                  "-f", "plain", "-o", "_s.bin", "_d.bin")
        with open(spath, "rb") as f:
            return f.read()


def anchor_payload(device_id: str, seq: int, chain_head: bytes, counter: int) -> bytes:
    return json.dumps({
        "dev": device_id, "upto_seq": seq,
        "chain": chain_head.hex(), "counter": counter,
    }, separators=(",", ":"), sort_keys=True).encode()
