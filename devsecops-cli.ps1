<#
.SYNOPSIS
Launches the DevSecOps Terminal Control Plane (interactive TUI or CLI subcommands).
Uses local Python if installed, otherwise executes inside the running Compose 'api' container.
#>
[CmdletBinding()]
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$CliArgs
)

$ErrorActionPreference = "Stop"
$RepoRoot = $PSScriptRoot
$ApiSrc = Join-Path $RepoRoot "services\api"

# Prefer native Python on host when available (connects to https://localhost:8443)
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command py -ErrorAction SilentlyContinue }

if ($py -and $py.Source -notlike "*\WindowsApps\python.exe") {
    $env:PYTHONPATH = $ApiSrc
    & $py.Source -m devsecops.cli @CliArgs
    exit $LASTEXITCODE
}

# Fallback: run inside the running api container using the Compose internal HTTPS nginx endpoint
$hasUrl = $false
foreach ($a in $CliArgs) {
    if ($a -eq "--url" -or $a -like "--url=*") { $hasUrl = $true; break }
}

$extra = @()
if (-not $hasUrl) {
    $extra = @("--url", "https://web", "--origin", "https://localhost:8443")
}

$execFlags = @("compose", "exec")
if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected) {
    $execFlags += "-T"
}
$execFlags += @("-e", "DEVSECOPS_CLI_SESSION=/tmp/devsecops-cli-session.json", "-e", "FORCE_COLOR=1", "api", "python", "-m", "devsecops.cli")
$execFlags += $extra
$execFlags += $CliArgs

& docker @execFlags
exit $LASTEXITCODE

