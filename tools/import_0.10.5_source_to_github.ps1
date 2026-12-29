[CmdletBinding()]
param(
  [Parameter(Mandatory=$true)][string]$RepositoryPath,
  [Parameter(Mandatory=$true)][string]$ArchivePath,
  [string]$Branch="main"
)
$ErrorActionPreference="Stop"
$Expected="86341b74eebfb5b2c096610cff5270c8cc159cd884c878b992794946cb7e4b24"
$Repo=(Resolve-Path -LiteralPath $RepositoryPath).Path
$Zip=(Resolve-Path -LiteralPath $ArchivePath).Path
$origin=(& git -C $Repo remote get-url origin).Trim()
if($origin -notmatch "ecopoxileher62-ctrl/CDriveMaster(\.git)?$"){throw "Wrong repository: $origin"}
if((& git -C $Repo branch --show-current).Trim() -ne $Branch){throw "Wrong branch"}
if(& git -C $Repo status --porcelain){throw "Working tree must be clean"}
if((Get-FileHash $Zip -Algorithm SHA256).Hash.ToLowerInvariant() -ne $Expected){throw "ZIP SHA256 mismatch"}
& git -C $Repo pull --ff-only origin $Branch
if($LASTEXITCODE -ne 0){throw "Pull failed"}
$tmp=Join-Path $env:TEMP ("cdm-import-"+[guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory $tmp|Out-Null
try{
 Expand-Archive -LiteralPath $Zip -DestinationPath $tmp
 $src=Join-Path $tmp "CDriveMaster"
 $manifest=Get-Content (Join-Path $src "G8.0.6-SHA256-MANIFEST.json") -Raw -Encoding UTF8|ConvertFrom-Json
 if($manifest.version -ne "0.10.5"){throw "Unexpected version"}
 $n=0
 foreach($e in $manifest.files){
  $f=Join-Path $src ($e.path -replace '/', '\')
  if(!(Test-Path -LiteralPath $f -PathType Leaf)){throw "Missing $($e.path)"}
  $i=Get-Item -LiteralPath $f
  if($i.Length -ne [int64]$e.size_bytes){throw "Size mismatch $($e.path)"}
  if((Get-FileHash -LiteralPath $f -Algorithm SHA256).Hash.ToLowerInvariant() -ne $e.sha256){throw "Hash mismatch $($e.path)"}
  $n++
 }
 if($n -ne 227){throw "Expected 227 verified files; got $n"}
 $copy=@("src","tests","packaging","pyproject.toml","run_scan.bat","启动 C Drive Master.bat","安全瘦身中心.bat","安装并启动 C Drive Master.bat")
 $copy+=@("G7.4.1-SHA256-MANIFEST.json","G7.5.1-SHA256-MANIFEST.json","G7.6.1-SHA256-MANIFEST.json","G7.7.1-SHA256-MANIFEST.json","G7.8.1-SHA256-MANIFEST.json","G7.9.1-SHA256-MANIFEST.json","G8.0.1-SHA256-MANIFEST.json","G8.0.2-SHA256-MANIFEST.json","G8.0.3-SHA256-MANIFEST.json","G8.0.4-SHA256-MANIFEST.json","G8.0.5-SHA256-MANIFEST.json","G8.0.6-SHA256-MANIFEST.json")
 foreach($p in $copy){
  $a=Join-Path $src $p;$b=Join-Path $Repo $p
  if(!(Test-Path -LiteralPath $a)){throw "Missing import path $p"}
  if(Test-Path -LiteralPath $a -PathType Container){if(Test-Path $b){Remove-Item $b -Recurse -Force};Copy-Item $a $b -Recurse}
  else{Copy-Item $a $b -Force}
 }
 $from=Join-Path $src "docs";$to=Join-Path $Repo "docs"
 Get-ChildItem $from -File -Recurse|ForEach-Object{
  $rel=$_.FullName.Substring($from.Length).TrimStart('\','/')
  $dest=Join-Path $to $rel
  if(!(Test-Path $dest)){New-Item -ItemType Directory (Split-Path $dest) -Force|Out-Null;Copy-Item $_.FullName $dest}
 }
 & git -C $Repo add -- src tests packaging docs pyproject.toml run_scan.bat "启动 C Drive Master.bat" "安全瘦身中心.bat" "安装并启动 C Drive Master.bat" G7*.json G8*.json
 if($LASTEXITCODE -ne 0){throw "git add failed"}
 & git -C $Repo commit -m "chore: import complete C Drive Master 0.10.5 source tree"
 if($LASTEXITCODE -ne 0){throw "commit failed"}
 & git -C $Repo push origin $Branch
 if($LASTEXITCODE -ne 0){throw "push failed; local commit retained"}
 Write-Host "SUCCESS: 227 manifest entries verified and pushed."
 & git -C $Repo log -1 --oneline
}finally{if(Test-Path $tmp){Remove-Item $tmp -Recurse -Force}}
