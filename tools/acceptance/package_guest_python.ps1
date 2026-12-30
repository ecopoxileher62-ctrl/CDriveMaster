<#
    Packs the host Python interpreter into a portable archive.

    The acceptance suites need an interpreter inside the guest, and they also
    need tkinter, because three of them create real windows.  The embedded
    distribution of Python does not ship tkinter, so the full installation is
    packed instead of downloaded.  Packing the interpreter that already runs
    on the build machine also guarantees that the guest and the host use the
    same version.

    Parameters:
      PythonExe  the interpreter to pack; the current one is used by default
      Target     the archive that is written
#>
[CmdletBinding()]
param(
    [string]$PythonExe = "",
    [string]$Target = ""
)

$ErrorActionPreference = "Stop"

if (-not $PythonExe) {
    $command = Get-Command python.exe -ErrorAction SilentlyContinue
    if (-not $command) { throw "no python interpreter was found" }
    $PythonExe = $command.Source
}
if (-not $Target) {
    $Target = Join-Path (Split-Path -Parent $PSScriptRoot) "guest-python.zip"
}

$root = Split-Path -Parent $PythonExe
if (-not (Test-Path $root)) { throw "the interpreter directory is missing" }

# The files that sit next to the interpreter and are needed at run time.
$rootFiles = @(
    "python.exe",
    "pythonw.exe",
    "python3.dll",
    "vcruntime140.dll",
    "vcruntime140_1.dll"
)
# The version specific runtime and the standard library, including tkinter.
$rootDirectories = @("DLLs", "Lib", "tcl")

# The parts of the standard library that the suites never use.  Dropping them
# keeps the archive small, which matters because it travels into the guest.
$excludedDirectories = @(
    "Lib\site-packages\pip",
    "Lib\site-packages\pip-",
    "Lib\site-packages\setuptools",
    "Lib\site-packages\setuptools-",
    "Lib\site-packages\wheel",
    "Lib\site-packages\wheel-",
    "Lib\site-packages\pkg_resources",
    "Lib\test",
    "Lib\idlelib",
    "Lib\turtledemo",
    "Lib\lib2to3",
    "Lib\distutils"
)
$excludedSuffixes = @("__pycache__", ".pyc", ".pyo")

function Test-Excluded([string]$relativePath) {
    $normalized = $relativePath -replace "/", "\"
    foreach ($prefix in $excludedDirectories) {
        if ($normalized -like "$prefix*") { return $true }
    }
    $parts = $normalized -split "\\"
    foreach ($part in $parts) {
        if ($excludedSuffixes -contains $part) { return $true }
    }
    return $false
}

$files = New-Object System.Collections.Generic.List[object]
foreach ($name in $rootFiles) {
    $path = Join-Path $root $name
    if (Test-Path $path) {
        $files.Add([pscustomobject]@{ Full = $path; Entry = $name })
    }
}
foreach ($directory in $rootDirectories) {
    $path = Join-Path $root $directory
    if (-not (Test-Path $path)) { continue }
    Get-ChildItem $path -Recurse -File | ForEach-Object {
        $relative = $_.FullName.Substring($root.Length).TrimStart("\")
        if (Test-Excluded $relative) { return }
        $files.Add([pscustomobject]@{
            Full = $_.FullName
            Entry = $relative.Replace("\", "/")
        })
    }
}

if ($files.Count -eq 0) { throw "the interpreter directory holds nothing to pack" }

Add-Type -AssemblyName System.IO.Compression.FileSystem
if (Test-Path $Target) { Remove-Item $Target -Force }
$archive = [System.IO.Compression.ZipFile]::Open($Target, "Create")
try {
    foreach ($file in $files) {
        $entry = $archive.CreateEntry($file.Entry, [System.IO.Compression.CompressionLevel]::Optimal)
        $entryStream = $entry.Open()
        try {
            $input = [System.IO.File]::OpenRead($file.Full)
            try {
                $input.CopyTo($entryStream)
            } finally {
                $input.Dispose()
            }
        } finally {
            $entryStream.Dispose()
        }
    }
} finally {
    $archive.Dispose()
}

$size = (Get-Item $Target).Length
Write-Output ("packed {0} files into {1} ({2:N1} MB)" -f $files.Count, $Target, ($size / 1MB))
