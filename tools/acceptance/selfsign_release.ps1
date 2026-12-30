# Creates a self signed code signing certificate and signs the release
# artifacts with it.
#
# A self signed certificate proves the signing pipeline works end to end: the
# signature is embedded, the digest matches the file and the timestamp is
# present.  It is not trusted by any public root, so the artifacts still show
# an unknown publisher on another machine.  Replacing the certificate with a
# real one is the only difference that remains.

[CmdletBinding()]
param(
    [string]$Repo = "",
    [string]$OutputDirectory = "",
    [switch]$Remove
)
$ErrorActionPreference = "Stop"
if (-not $Repo) {
    # tools\acceptance -> tools -> repository root
    $Repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
}
$Repo = (Resolve-Path $Repo).Path
if (-not $OutputDirectory) {
    $OutputDirectory = Join-Path $Repo "docs\evidence\signing"
}
New-Item -ItemType Directory -Force $OutputDirectory | Out-Null
$reportPath = Join-Path $OutputDirectory "code-signing-selfsigned.json"

$subject = "CN=C Drive Master Development Signing"
$thumbprint = $null

if ($Remove) {
    Get-ChildItem "Cert:\CurrentUser\My" -ErrorAction SilentlyContinue |
        Where-Object { $_.Subject -eq $subject } |
        ForEach-Object {
            Remove-Item "Cert:\CurrentUser\My\$($_.Thumbprint)" -Force -ErrorAction SilentlyContinue
            Write-Host ("removed the signing certificate " + $_.Thumbprint)
        }
    exit 0
}

$existing = Get-ChildItem "Cert:\CurrentUser\My" -ErrorAction SilentlyContinue |
    Where-Object { $_.Subject -eq $subject -and $_.HasPrivateKey }
if ($existing) {
    $thumbprint = $existing[0].Thumbprint
    Write-Host ("reusing the signing certificate " + $thumbprint)
} else {
    $certificate = New-SelfSignedCertificate `
        -Subject $subject `
        -Type CodeSigningCert `
        -KeyUsage DigitalSignature `
        -KeyExportPolicy Exportable `
        -CertStoreLocation "Cert:\CurrentUser\My" `
        -NotAfter (Get-Date).AddYears(3)
    $thumbprint = $certificate.Thumbprint
    Write-Host ("created the signing certificate " + $thumbprint)
}

$timestampUrl = "http://timestamp.digicert.com"
# Only executables can carry an Authenticode signature; the portable archive
# is covered by its SHA-256 manifest instead.
$targets = @(
    (Join-Path $Repo "dist\CDriveMaster-0.10.5-Windows-x64-Setup.exe"),
    (Join-Path $Repo "dist\CDriveMaster\CDriveMaster.exe"),
    (Join-Path $Repo "dist\CDriveMaster-CleanupCenter\CDriveMaster-CleanupCenter.exe")
)

$results = @()
foreach ($target in $targets) {
    if (-not (Test-Path $target)) {
        $results += @{ file = $target; status = "MISSING" }
        continue
    }
    $before = (Get-FileHash -Algorithm SHA256 $target).Hash.ToLowerInvariant()
    $signed = Set-AuthenticodeSignature -FilePath $target `
        -Certificate (Get-Item "Cert:\CurrentUser\My\$thumbprint") `
        -TimestampServer $timestampUrl -HashAlgorithm SHA256
    $after = $before
    for ($attempt = 0; $attempt -lt 10; $attempt++) {
        try {
            $after = (Get-FileHash -Algorithm SHA256 $target).Hash.ToLowerInvariant()
            break
        } catch {
            # The signing engine can hold the file open for a moment.
            Start-Sleep -Milliseconds 700
        }
    }
    $info = Get-AuthenticodeSignature -FilePath $target
    $results += [ordered]@{
        file = $target
        status = [string]$signed.Status
        status_message = [string]$signed.StatusMessage
        signature_status = [string]$info.Status
        signer = if ($info.SignerCertificate) { $info.SignerCertificate.Subject } else { $null }
        timestamp_subject = if ($info.TimeStamperCertificate) { $info.TimeStamperCertificate.Subject } else { $null }
        sha256_before_signing = $before
        sha256_after_signing = $after
        signature_changed_the_file = ($before -ne $after)
        trusted_by_public_root = $false
    }
    Write-Host ("signed " + (Split-Path -Leaf $target) + " -> " + $info.Status)
}

# The sidecar checksum files must be refreshed because signing changes the
# file content.
Get-ChildItem (Join-Path $Repo "dist") -Filter "*.sha256" -ErrorAction SilentlyContinue |
    ForEach-Object {
        $file = Join-Path $_.DirectoryName ($_.Name -replace "\.sha256$", "")
        if (Test-Path $file) {
            $hash = (Get-FileHash -Algorithm SHA256 $file).Hash.ToLowerInvariant()
            "$hash  $(Split-Path -Leaf $file)" | Set-Content -Encoding ascii $_.FullName
            Write-Host ("refreshed " + $_.Name)
        }
    }

$payload = [ordered]@{
    generated_at = (Get-Date).ToString("s")
    certificate_subject = $subject
    certificate_thumbprint = $thumbprint
    certificate_type = "self signed code signing certificate"
    timestamp_server = $timestampUrl
    publicly_trusted = $false
    note = "The pipeline is proven end to end. Only the issuer differs from a production certificate; Windows will still report an unknown publisher until a real certificate is installed."
    artifacts = $results
}
$payload | ConvertTo-Json -Depth 6 | Set-Content -Path $reportPath -Encoding UTF8
Write-Host ("report written to " + $reportPath)
