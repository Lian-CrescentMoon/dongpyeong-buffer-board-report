#!/usr/bin/env python3
"""Generate the server (recipient) keypair. In production the private half is
created inside an HSM/KMS and never exists as a file."""
import sys
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
sk = X25519PrivateKey.generate()
open(sys.argv[1], "wb").write(sk.private_bytes_raw())
open(sys.argv[2], "wb").write(sk.public_key().public_bytes_raw())
print("private:", sys.argv[1], "(server/KMS only)")
print("public :", sys.argv[2], "(shipped to the device)")
