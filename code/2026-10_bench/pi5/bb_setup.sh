#!/bin/sh
# One-time setup of the bench buffer board on the Pi 5 (bench v1).
# Run from ~/bb as asclab; uses sudo for system paths. Safe to re-run.
set -eu
cd "$(dirname "$0")"
export TPM2TOOLS_TCTI=device:/dev/tpmrm0

sudo install -d -m 755 /etc/bb
sudo install -d -o asclab -g asclab -m 750 /var/lib/bb /var/lib/bb/buf
sudo install -m 644 bb-tmpfiles.conf /etc/tmpfiles.d/bb.conf
sudo systemd-tmpfiles --create /etc/tmpfiles.d/bb.conf
sudo install -m 644 bb.env /etc/bb/bb.env
sudo install -m 644 server_pk.raw /etc/bb/server_pk.raw

# Segment signing key: unrestricted ECDSA P-256 created INSIDE the TPM under the
# storage key 0x81000001 and made persistent at 0x81000002. The private half never
# leaves the TPM. (A restricted key cannot sign an external digest - 08-15 finding.)
if tpm2_readpublic -c 0x81000002 >/dev/null 2>&1; then
  echo "signing key 0x81000002 already exists"
else
  t=$(mktemp -d /run/bb/keygen.XXXX)
  tpm2_create -C 0x81000001 -G ecc256:ecdsa-sha256 -g sha256 \
    -a "fixedtpm|fixedparent|sensitivedataorigin|userwithauth|noda|sign" \
    -u "$t/sign.pub" -r "$t/sign.priv" >/dev/null
  tpm2_load -C 0x81000001 -u "$t/sign.pub" -r "$t/sign.priv" -c "$t/sign.ctx" >/dev/null
  tpm2_evictcontrol -C o -c "$t/sign.ctx" 0x81000002 >/dev/null
  rm -rf "$t"
  echo "created signing key 0x81000002"
fi
tpm2_readpublic -c 0x81000002 -f pem -o /var/lib/bb/sign_pub.pem >/dev/null
echo "counter now: $(tpm2_nvread 0x1500001 | od -An -tu8 --endian=big | tr -d ' ')"

sudo install -m 644 bb-recorder.service /etc/systemd/system/bb-recorder.service
sudo install -m 644 bb-sealer.service /etc/systemd/system/bb-sealer.service
sudo systemctl daemon-reload
echo "setup done (services installed, not started)"
