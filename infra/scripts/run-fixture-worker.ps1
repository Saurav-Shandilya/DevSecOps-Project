Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Push-Location $repoRoot
try {
    function Resolve-Python {
        foreach ($candidate in @(
            @{ Exe = 'py'; Args = @('-3') },
            @{ Exe = 'python'; Args = @() },
            @{ Exe = 'python3'; Args = @() }
        )) {
            $cmd = Get-Command $candidate.Exe -ErrorAction SilentlyContinue
            if (-not $cmd) { continue }
            try {
                $null = & $cmd.Source @($candidate.Args + @('--version')) 2>$null
                if ($LASTEXITCODE -eq 0) {
                    return @{ Exe = $cmd.Source; Args = $candidate.Args }
                }
            } catch {
                continue
            }
        }
        throw 'Python 3.12+ is required on PATH (or via the py launcher) to run the fixture worker.'
    }

    $envPath = Join-Path $repoRoot '.env'
    if (-not (Test-Path $envPath)) {
        throw '.env not found. Run .\infra\scripts\setup-dev.ps1 first.'
    }

    $tokenLine = Get-Content $envPath | Where-Object { $_ -match '^FIXTURE_WORKER_TOKEN=(.+)$' } | Select-Object -First 1
    if (-not $tokenLine -or $tokenLine -notmatch '^FIXTURE_WORKER_TOKEN=(.+)$') {
        throw 'FIXTURE_WORKER_TOKEN is missing in .env. Run .\infra\scripts\setup-dev.ps1 first.'
    }
    $token = $matches[1].Trim()

    $py = Resolve-Python
    $catalogDir = Join-Path ([System.IO.Path]::GetTempPath()) ('devsecops-catalog-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Force -Path $catalogDir | Out-Null

    try {
        & $py.Exe @($py.Args + @('examples/phase3/build_catalog.py', $catalogDir))
        if ($LASTEXITCODE -ne 0) {
            throw "build_catalog.py failed with exit code $LASTEXITCODE."
        }

        $env:DEVSECOPS_WORKER_ENROLLMENT = $token
        $catalogPath = Join-Path $catalogDir 'catalog.json'
        & $py.Exe @($py.Args + @(
            'services/worker/runner.py',
            '--profile', 'trusted-fixture',
            '--catalog', $catalogPath,
            '--unlink-catalog',
            '--ca', 'infra/nginx/certs/localhost.crt'
        ) + $args)
        exit $LASTEXITCODE
    } finally {
        Remove-Item Env:DEVSECOPS_WORKER_ENROLLMENT -ErrorAction SilentlyContinue
        Remove-Item -Path $catalogDir -Recurse -Force -ErrorAction SilentlyContinue
    }
} finally {
    Pop-Location
}

