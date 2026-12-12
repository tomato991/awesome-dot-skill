# awesome-dot-skill installer for Windows (PowerShell 5+).
#   irm https://raw.githubusercontent.com/tomato991/awesome-dot-skill/v0.1.3/install.ps1 | iex
#
# Installs into $env:LOCALAPPDATA\agent-workflow-kit and wrappers into the same
# folder; no admin rights, no PATH rewrite, idempotent.
param(
  if (-not $env:AWFK_DEFAULT_VERSION) { $env:AWFK_DEFAULT_VERSION = "v0.1.3" }
  [string]$Version = $(if ($env:AWFK_VERSION) { $env:AWFK_VERSION } else { $env:AWFK_DEFAULT_VERSION }),
  [string]$Repo = $(if ($env:AWFK_REPO) { $env:AWFK_REPO } else { "tomato991/awesome-dot-skill" }),
  [string]$Prefix = $(if ($env:AWFK_PREFIX) { $env:AWFK_PREFIX } else { Join-Path $env:LOCALAPPDATA "agent-workflow-kit" }),
  [string]$From = "",
  [switch]$Uninstall,
  [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$tools = @("claim", "merge_gate", "verify_publish", "trusted_runner", "regression_gate", "artifact_store")

function Say($m) { Write-Host $m }
function Fail($m) { Write-Error $m; exit 1 }

if ($Uninstall) {
  foreach ($t in $tools) { Remove-Item (Join-Path $Prefix "awfk-$t.cmd") -ErrorAction SilentlyContinue }
  Remove-Item $Prefix -Recurse -Force -ErrorAction SilentlyContinue
  Say "uninstalled: $Prefix"
  exit 0
}

$py = $null
foreach ($c in @("python", "python3", "py")) {
  if (Get-Command $c -ErrorAction SilentlyContinue) {
    & $c -c "import sys; raise SystemExit(0 if sys.version_info >= (3,8) else 1)" 2>$null
    if ($LASTEXITCODE -eq 0) { $py = $c; break }
  }
}
if (-not $py) { Fail "Python 3.8+ not found (winget install Python.Python.3.12)" }
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Fail "git not found (winget install Git.Git)" }
Say "awesome-dot-skill - windows - python=$py - version=$Version"

$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ("awfk-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
  $srcDir = $null
  if ($From) {
    if ($From -match "^https?://") {
      $tar = Join-Path $tmp "src.zip"
      if ($From -match "\.zip($|\?)") { Invoke-WebRequest $From -OutFile $tar; Expand-Archive $tar -DestinationPath $tmp }
      else {
        $tar = Join-Path $tmp "src.tar.gz"
        Invoke-WebRequest $From -OutFile $tar
        tar -xzf $tar -C $tmp
      }
      $srcDir = Get-ChildItem $tmp -Directory | Where-Object { $_.Name -like "*awesome-dot-skill*" } | Select-Object -First 1
      if ($srcDir) { $srcDir = $srcDir.FullName }
    } else { $srcDir = $From }
  } elseif (Test-Path (Join-Path (Get-Location) "scripts")) {
    $srcDir = (Get-Location).Path
  } else {
    $url = "https://codeload.github.com/$Repo/zip/refs/tags/$Version"
    $zip = Join-Path $tmp "src.zip"
    Say "downloading $url"
    Invoke-WebRequest $url -OutFile $zip
    Expand-Archive $zip -DestinationPath $tmp
    $srcDir = (Get-ChildItem $tmp -Directory | Where-Object { $_.Name -like "*awesome-dot-skill*" } | Select-Object -First 1).FullName
  }
  if (-not $srcDir) { Fail "source tree not found" }

  if ($DryRun) { Say "would install $srcDir -> $Prefix"; exit 0 }
  New-Item -ItemType Directory -Path $Prefix -Force | Out-Null
  foreach ($d in @("scripts", "adapters", "tests", "docs", "examples")) {
    $s = Join-Path $srcDir $d
    if (Test-Path $s) { Copy-Item $s (Join-Path $Prefix $d) -Recurse -Force }
  }
  foreach ($f in @("README.md", "README.zh-CN.md", "LICENSE", "CHANGELOG.md", "SECURITY.md", "Makefile")) {
    $s = Join-Path $srcDir $f
    if (Test-Path $s) { Copy-Item $s (Join-Path $Prefix $f) -Force }
  }

  foreach ($t in $tools) {
    $script = Join-Path $Prefix "scripts\$t.py"
    if (Test-Path $script) {
      $cmd = Join-Path $Prefix "awfk-$t.cmd"
      "@echo off`r`n$py `"$script`" %*" | Set-Content -Encoding ASCII $cmd
    }
  }
  Say ""
  Say "installed: $Prefix"
  Say "wrappers : $Prefix\awfk-*.cmd"
  Say "add to PATH (user): [Environment]::SetEnvironmentVariable('Path', `$env:Path + ';$Prefix', 'User')"
} finally {
  Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
