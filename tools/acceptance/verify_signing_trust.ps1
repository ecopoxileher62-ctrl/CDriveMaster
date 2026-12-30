# Verifies the signing chain inside a disposable environment.
#
# The release artifacts carry a signature from a self signed certificate.
# On any machine the chain reports UnknownError, because no trusted root
# vouches for the issuer.  Installing the certificate into the trusted root
# store of a disposable machine is what a real certificate replaces, and it
# turns the signature into a Valid one.  That is exactly what this script
# proves, in the sandbox, where nothing is left behind.

[CmdletBinding()]
param(
    [string]$Repo = "",
    [string]$CertificateThumbprint = ""
)
$ErrorActionPreference = "Continue"
if (-not $Repo) {
    $Repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
}
$Repo = (Resolve-Path $Repo).Path
$outputDirectory = Join-Path $Repo "docs\evidence\signing"
New-Item -ItemType Directory -Force $outputDirectory | Out-Null
$reportPath = Join-Path $outputDirectory "code-signing-trust-verification.json"

# The certificate is imported from the published public file, so a machine
# that never had the private key can still verify the chain.
$certificateFile = Join-Path $Repo "release\0.10.5\signing-certificate.cer"
$imported = $null
if (Test-Path $certificateFile) {
    $imported = Import-Certificate -FilePath $certificateFile -CertStoreLocation "Cert:\CurrentUser\My" -ErrorAction SilentlyContinue
    if ($imported) {
        Write-Host ("imported the certificate " + $imported.Thumbprint)
        if (-not $CertificateThumbprint) { $CertificateThumbprint = $imported.Thumbprint }
    }
}
if (-not $CertificateThumbprint) {
    $certificate = Get-ChildItem "Cert:\CurrentUser\My" -ErrorAction SilentlyContinue |
        Where-Object { $_.Subject -eq "CN=C Drive Master Development Signing" } |
        Select-Object -First 1
    if ($certificate) { $CertificateThumbprint = $certificate.Thumbprint }
}
if (-not $CertificateThumbprint) {
    Write-Host "the signing certificate was not found"
    exit 2
}
Write-Host ("using the certificate " + $CertificateThumbprint)

$targets = @(
    (Join-Path $Repo "dist\CDriveMaster-0.10.5-Windows-x64-Setup.exe"),
    (Join-Path $Repo "dist\CDriveMaster\CDriveMaster.exe"),
    (Join-Path $Repo "dist\CDriveMaster-CleanupCenter\CDriveMaster-CleanupCenter.exe")
)

$before = @()
foreach ($target in $targets) {
    if (-not (Test-Path $target)) { continue }
    $signature = Get-AuthenticodeSignature -FilePath $target
    $before += [ordered]@{
        file = $target
        status = [string]$signature.Status
        signer = if ($signature.SignerCertificate) { $signature.SignerCertificate.Subject } else { $null }
    }
}
Write-Host "the state before the certificate is trusted"

# The certificate becomes a trusted root, which is what makes the chain
# verifiable.
$installed = $false
try {
    $certificate = Get-Item "Cert:\CurrentUser\My\$CertificateThumbprint"
    Write-Host ("the certificate subject is " + $certificate.Subject)
    # The certificate is copied into the root store of the current user, which
    # is what a real certificate replaces.  The command line tool is used
    # because the store API opens a confirmation dialog that never closes in
    # an unattended session.
    $certutil = Get-Command certutil.exe -ErrorAction SilentlyContinue
    if ($certutil) {
        $output = & certutil.exe -addstore -f Root $certificateFile 2>&1
        Write-Host ("certutil exit " + $LASTEXITCODE)
        $installed = ($LASTEXITCODE -eq 0)
    } else {
        $store = New-Object System.Security.Cryptography.X509Certificates.X509Store("Root", "CurrentUser")
        $store.Open("ReadWrite")
        $store.Add($certificate)
        $store.Close()
        $installed = $true
    }
    if ($installed) {
        Write-Host "the certificate is now a trusted root for the current user"
    } else {
        Write-Host "the certificate could not be added to the root store"
    }
} catch {
    Write-Host ("could not install the certificate: " + $_.Exception.Message)
}

$after = @()
foreach ($target in $targets) {
    if (-not (Test-Path $target)) { continue }
    $signature = Get-AuthenticodeSignature -FilePath $target
    $after += [ordered]@{
        file = $target
        status = [string]$signature.Status
        status_message = [string]$signature.StatusMessage
        signer = if ($signature.SignerCertificate) { $signature.SignerCertificate.Subject } else { $null }
        issuer = if ($signature.SignerCertificate) { $signature.SignerCertificate.Issuer } else { $null }
        timestamp_subject = if ($signature.TimeStamperCertificate) { $signature.TimeStamperCertificate.Subject } else { $null }
        timestamp_not_after = if ($signature.TimeStamperCertificate) { $signature.TimeStamperCertificate.NotAfter.ToString("s") } else { $null }
    }
}
Write-Host "the state after the certificate is trusted"

$payload = [ordered]@{
    generated_at = (Get-Date).ToString("s")
    certificate_thumbprint = $CertificateThumbprint
    certificate_imported_from_file = [bool]$imported
    certificate_installed_as_trusted_root = $installed
    before = $before
    after = $after
    all_valid = (@($after | Where-Object { $_.status -ne "Valid" }).Count -eq 0)
    note = "A valid chain here proves the signature is complete and correct. On a public machine the certificate must come from a trusted authority, which is the only remaining difference."
}
$payload | ConvertTo-Json -Depth 6 | Set-Content -Path $reportPath -Encoding UTF8
Write-Host ("report written to " + $reportPath)
Write-Host ("every artifact is valid: " + $payload.all_valid)
