# Install Promptempo for this user on Windows. No administrator rights needed.
#
#   powershell -ExecutionPolicy Bypass -File install.ps1
#   powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall     (your data stays)
#
# Uses uv or pipx if you have one, otherwise a private Python environment.
param([switch]$Uninstall, [switch]$Force)
$ErrorActionPreference = "Stop"
$app = Join-Path $env:LOCALAPPDATA "promptempo-app"
function Have($n) { [bool](Get-Command $n -ErrorAction SilentlyContinue) }
function Run { param([string]$exe) & $exe @args; if ($LASTEXITCODE -ne 0) { throw "$exe failed with code $LASTEXITCODE" } }

if ($Uninstall) {
  if (Have "promptempo") { & promptempo setup --uninstall }
  if ((Have "uv") -and ((uv tool list 2>$null) -match "^promptempo ")) { Run uv tool uninstall promptempo }
  elseif ((Have "pipx") -and ((pipx list --short 2>$null) -match "^promptempo ")) { Run pipx uninstall promptempo }
  elseif (Test-Path $app) { Remove-Item -Recurse -Force $app }
  else { throw "Promptempo isn't installed for this user" }
  Write-Host "Removed. Your numbers are still in your data folder; delete it yourself if you want them gone."
  exit 0
}

$wheel = Get-ChildItem -Path $PSScriptRoot -Filter "promptempo-*.whl" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if ($wheel) { $pkg = $wheel.FullName }
elseif (Test-Path (Join-Path $PSScriptRoot "..\pyproject.toml")) { $pkg = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path }
else { throw "No promptempo-*.whl next to this script" }

if ((Have "pt") -and -not $Force) {
  $v = (& pt --version 2>$null) -join ""
  if ($v -notmatch "(?i)promptempo") { throw "Another program called pt is already installed. Use -Force to install anyway" }
}

if (Have "uv") { Run uv tool install --quiet --force --reinstall-package promptempo --python ">=3.10" $pkg }
elseif (Have "pipx") { Run pipx install --force $pkg }
else {
  $py = @("py", "python", "python3") | Where-Object { Have $_ } | Where-Object {
    & $_ -c "import sys, venv; sys.exit(sys.version_info < (3, 10))" 2>$null; $LASTEXITCODE -eq 0 } | Select-Object -First 1
  if (-not $py) { throw "This needs Python 3.10 or newer, uv, or pipx. The quickest way is uv: https://docs.astral.sh/uv/" }
  Run $py -m venv --clear $app
  Run (Join-Path $app "Scripts\python.exe") -m pip install --quiet --disable-pip-version-check $pkg
  $scripts = Join-Path $app "Scripts"
  Write-Host "Add this folder to your PATH, or run the command from there: $scripts"
}
Write-Host ""
Write-Host "Installed. In a new terminal:"
Write-Host "  pt              read your logs and show totals"
Write-Host "  pt ui           open the dashboard"
Write-Host "  pt me           your vibe type, level and badges"
Write-Host ""
Write-Host "Everything stays on this computer."
