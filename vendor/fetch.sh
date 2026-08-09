#!/usr/bin/env bash
# Fetch third-party files this project uses but does not redistribute.
#
# Currently one file: Sensirion's own STEP model of the SCD30, used as the 3D
# body for the socket footprint. It is 6.7 MB and is Sensirion's to distribute,
# not ours, so the repository refers to it rather than carrying it.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

URL="https://sensirion.com/media/documents/E9438033/61653143/Sensirion_CO2_Sensors_SCD30_POD_STEP_File.zip"
MEMBER="Sensirion_CO2_Sensors_SCD30_POD_STEP_File.step"
DEST="$HERE/SCD30_Sensirion.step"
# sha256 of the extracted .step, verified byte-for-byte against the copy this
# board was designed around. The footprint's 3D placement is solved from this
# model's own geometry (gen/probe.py), so a different revision could silently
# shift the sensor body - hence a pinned hash rather than a bare download.
SHA256="631817923aa10cb08566c3675760788406ec6e4b6507609176557cf0bce6c2fc"

have() {
  [ -f "$DEST" ] && [ "$(shasum -a 256 "$DEST" | cut -d' ' -f1)" = "$SHA256" ]
}

if have; then
  echo "vendor: SCD30_Sensirion.step already present and verified"
  exit 0
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "vendor: downloading SCD30 STEP model from sensirion.com ..."
curl -fsSL -o "$TMP/scd30.zip" "$URL"
unzip -q -o "$TMP/scd30.zip" -d "$TMP"
mv "$TMP/$MEMBER" "$DEST"

if ! have; then
  echo "vendor: CHECKSUM MISMATCH" >&2
  echo "  expected $SHA256" >&2
  echo "  got      $(shasum -a 256 "$DEST" | cut -d' ' -f1)" >&2
  echo "  Sensirion may have published a new revision; see vendor/README.md." >&2
  # Delete it. gen/probe.py decides whether to run by whether this file exists,
  # so leaving an unverified model here means the next step solves the footprint
  # placement against geometry this board was never designed around - and reports
  # a pass for it. A missing model is a reported skip; a wrong one is a lie.
  rm -f "$DEST"
  exit 1
fi

echo "vendor: SCD30_Sensirion.step verified ($(wc -c < "$DEST" | tr -d ' ') bytes)"
