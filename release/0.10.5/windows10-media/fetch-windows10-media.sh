#!/usr/bin/env bash
# Downloads and verifies the Windows 10 x64 evaluation image.
#
# The Microsoft download page renders its links in JavaScript, so the image is
# fetched through the official fwlink service instead.

set -euo pipefail

TARGET_DIR="${1:-$(pwd)}"
IMAGE="Win10_21H2_EnterpriseEval_x64_en-us.iso"
URL="https://software-download.microsoft.com/download/sg/444969d5-f34g-4e03-ac9d-1f9786c69161/19044.1288.211006-0501.21h2_release_svc_refresh_CLIENTENTERPRISEEVAL_OEMRET_x64FRE_en-us.iso"
EXPECTED="69efac1df9ec8066341d8c9b62297ddece0e6b805533fdb6dd66bc8034fba27a"

mkdir -p "$TARGET_DIR"
if [ ! -f "$TARGET_DIR/$IMAGE" ]; then
  echo "downloading $IMAGE"
  curl -L --fail --max-time 3600 --retry 3 -o "$TARGET_DIR/$IMAGE" "$URL"
fi

echo "verifying the digest"
ACTUAL=$(sha256sum "$TARGET_DIR/$IMAGE" | cut -d' ' -f1)
if [ "$ACTUAL" != "$EXPECTED" ]; then
  echo "the digest does not match: $ACTUAL" >&2
  exit 1
fi
echo "the image is verified: $ACTUAL"
echo "pass the path to the acceptance harness:"
echo "  powershell -ExecutionPolicy Bypass -File tools/acceptance/windows10_vm_harness.ps1 -IsoPath \"$TARGET_DIR/$IMAGE\""
