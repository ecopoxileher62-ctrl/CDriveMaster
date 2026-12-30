# Windows 10 x64 installation media

The acceptance run for Windows 10 needs installation media.  The Microsoft
download page renders its links in JavaScript, but the official ``fwlink``
service resolves them, so the image can be fetched without the page.

## Image

| | |
|---|---|
| Edition | Windows 10 Enterprise Evaluation, version 21H2 (build 19044) |
| Architecture | x64 |
| Language | English (United States) |
| Size | 5 344 178 176 bytes |
| SHA-256 | `69efac1df9ec8066341d8c9b62297ddece0e6b805533fdb6dd66bc8034fba27a` |
| Source | `https://go.microsoft.com/fwlink/p/?LinkID=2195400` |

## Fetch and verify

```powershell
$target = "D:\iso"
New-Item -ItemType Directory -Force $target | Out-Null
curl.exe -L --fail --max-time 3600 --retry 3 `
  -o "$target\Win10_21H2_EnterpriseEval_x64_en-us.iso" `
  "https://software-download.microsoft.com/download/sg/444969d5-f34g-4e03-ac9d-1f9786c69161/19044.1288.211006-0501.21h2_release_svc_refresh_CLIENTENTERPRISEEVAL_OEMRET_x64FRE_en-us.iso"

$expected = "69efac1df9ec8066341d8c9b62297ddece0e6b805533fdb6dd66bc8034fba27a"
$actual = (Get-FileHash "$target\Win10_21H2_EnterpriseEval_x64_en-us.iso" -Algorithm SHA256).Hash.ToLower()
if ($actual -ne $expected) { throw "the image digest does not match: $actual" }
Write-Host "the image is verified"
```

## Known limitation of this image

The image is a UDF only image without an El Torito boot record.  A machine
with a legacy BIOS can install from it, and the setup program of the image
runs on a UEFI machine, but the UEFI firmware of a virtual machine refuses
to boot from the media directly and reports "the boot loader failed".

That is why the acceptance harness cannot start a Hyper-V generation 2 guest
from this image.  Two ways around it:

1. Use a generation 1 guest.  This needs the firmware virtualization of the
   host, which is disabled on this machine
   (``Win32_Processor.VirtualizationFirmwareEnabled`` is ``False``).
2. Add an El Torito EFI boot record that points at the ``efi\\boot\\bootx64.efi``
   file that the image already contains.  The Windows SDK tool
   ``oscdimg.exe`` does this, and it is part of the Windows ADK.

The acceptance harness in ``tools/acceptance/windows10_vm_harness.ps1``
performs the rest of the work: it creates a generation 2 guest with a second
disk, copies the source and the release artifacts over a PowerShell Direct
session, runs the acceptance suites and the high impact verification inside
the guest, copies the evidence back and restores the checkpoint.
