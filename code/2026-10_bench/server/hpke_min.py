"""
Minimal RFC 9180 HPKE, base mode.
Suite: DHKEM(X25519, HKDF-SHA256) / HKDF-SHA256 / AES-256-GCM

NOTE FOR PRODUCTION: this is a compact reference implementation written to
validate the cache architecture. Ship a vetted HPKE library instead
(e.g. the `hpke` PyPI package, or your language's audited implementation).
The wire format here follows RFC 9180 so swapping it out is mechanical.
"""
import hmac
import hashlib
from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey, X25519PublicKey,
)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

KEM_ID, KDF_ID, AEAD_ID = 0x0020, 0x0001, 0x0002
NK, NN, NSECRET = 32, 12, 32
HASH = hashlib.sha256
NH = 32

SUITE_ID = b"HPKE" + KEM_ID.to_bytes(2, "big") + KDF_ID.to_bytes(2, "big") + AEAD_ID.to_bytes(2, "big")
KEM_SUITE_ID = b"KEM" + KEM_ID.to_bytes(2, "big")


def _extract(salt: bytes, ikm: bytes) -> bytes:
    return hmac.new(salt or b"\x00" * NH, ikm, HASH).digest()


def _expand(prk: bytes, info: bytes, length: int) -> bytes:
    out, t, i = b"", b"", 1
    while len(out) < length:
        t = hmac.new(prk, t + info + bytes([i]), HASH).digest()
        out += t
        i += 1
    return out[:length]


def _labeled_extract(salt: bytes, label: bytes, ikm: bytes, suite_id: bytes) -> bytes:
    return _extract(salt, b"HPKE-v1" + suite_id + label + ikm)


def _labeled_expand(prk: bytes, label: bytes, info: bytes, length: int, suite_id: bytes) -> bytes:
    labeled_info = length.to_bytes(2, "big") + b"HPKE-v1" + suite_id + label + info
    return _expand(prk, labeled_info, length)


def _extract_and_expand(dh: bytes, kem_context: bytes) -> bytes:
    eae_prk = _labeled_extract(b"", b"eae_prk", dh, KEM_SUITE_ID)
    return _labeled_expand(eae_prk, b"shared_secret", kem_context, NSECRET, KEM_SUITE_ID)


def encap(pk_r: X25519PublicKey):
    sk_e = X25519PrivateKey.generate()
    enc = sk_e.public_key().public_bytes_raw()
    dh = sk_e.exchange(pk_r)
    return _extract_and_expand(dh, enc + pk_r.public_bytes_raw()), enc


def decap(enc: bytes, sk_r: X25519PrivateKey) -> bytes:
    dh = sk_r.exchange(X25519PublicKey.from_public_bytes(enc))
    return _extract_and_expand(dh, enc + sk_r.public_key().public_bytes_raw())


def _key_schedule(shared_secret: bytes, info: bytes):
    psk_id_hash = _labeled_extract(b"", b"psk_id_hash", b"", SUITE_ID)
    info_hash = _labeled_extract(b"", b"info_hash", info, SUITE_ID)
    ks_context = bytes([0]) + psk_id_hash + info_hash          # mode_base = 0
    secret = _labeled_extract(shared_secret, b"secret", b"", SUITE_ID)
    key = _labeled_expand(secret, b"key", ks_context, NK, SUITE_ID)
    base_nonce = _labeled_expand(secret, b"base_nonce", ks_context, NN, SUITE_ID)
    return key, base_nonce


def seal(pk_r: X25519PublicKey, info: bytes, aad: bytes, plaintext: bytes):
    """Returns (enc, ciphertext). Single-shot, sequence number 0."""
    shared, enc = encap(pk_r)
    key, nonce = _key_schedule(shared, info)
    return enc, AESGCM(key).encrypt(nonce, plaintext, aad)


def open_(sk_r: X25519PrivateKey, enc: bytes, info: bytes, aad: bytes, ciphertext: bytes) -> bytes:
    shared = decap(enc, sk_r)
    key, nonce = _key_schedule(shared, info)
    return AESGCM(key).decrypt(nonce, ciphertext, aad)
