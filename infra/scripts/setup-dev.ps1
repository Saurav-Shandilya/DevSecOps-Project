Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Push-Location $repoRoot
try {
    function New-HexToken {
        $bytes = New-Object byte[] 32
        $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        try {
            $rng.GetBytes($bytes)
        } finally {
            $rng.Dispose()
        }
        return ([System.BitConverter]::ToString($bytes) -replace '-', '').ToLowerInvariant()
    }

    function Find-OpenSsl {
        $cmd = Get-Command openssl -ErrorAction SilentlyContinue
        if ($cmd) { return $cmd.Source }
        foreach ($candidate in @(
            (Join-Path $env:ProgramFiles 'Git\usr\bin\openssl.exe'),
            (Join-Path ${env:ProgramFiles(x86)} 'Git\usr\bin\openssl.exe')
        )) {
            if ($candidate -and (Test-Path $candidate)) { return $candidate }
        }
        return $null
    }

    $utf8NoBom = [System.Text.UTF8Encoding]::new($false)
    $envPath = Join-Path $repoRoot '.env'
    $examplePath = Join-Path $repoRoot '.env.example'

    if (-not (Test-Path $envPath)) {
        $content = [System.IO.File]::ReadAllText($examplePath)
        $postgresPassword = New-HexToken
        $appPassword = New-HexToken
        $content = [regex]::Replace($content, '(?m)^POSTGRES_PASSWORD=\r?$', "POSTGRES_PASSWORD=$postgresPassword")
        $content = [regex]::Replace($content, '(?m)^DB_APP_PASSWORD=\r?$', "DB_APP_PASSWORD=$appPassword")
        [System.IO.File]::WriteAllText($envPath, ($content -replace "`r`n", "`n"), $utf8NoBom)
    }

    $lines = [System.Collections.Generic.List[string]]::new(
        [string[]]([System.IO.File]::ReadAllText($envPath) -split "`r?`n")
    )
    if ($lines.Count -gt 0 -and $lines[$lines.Count - 1] -eq '') {
        $lines.RemoveAt($lines.Count - 1)
    }

    $keys = @(
        'INTERNAL_TOKEN', 'SOURCE_VAULT_TOKEN', 'VAULT_MASTER_KEY',
        'EXECUTION_DB_PASSWORD', 'EXECUTION_SOURCE_TOKEN', 'EXECUTION_VAULT_TOKEN', 'FIXTURE_WORKER_TOKEN',
        'AI_DB_PASSWORD', 'AI_GATEWAY_TOKEN', 'AI_VAULT_TOKEN', 'REMEDIATION_TOKEN'
    )

    foreach ($key in $keys) {
        $matched = $false
        for ($i = 0; $i -lt $lines.Count; $i++) {
            if ($lines[$i] -match "^$([regex]::Escape($key))=(.*)$") {
                $matched = $true
                if ([string]::IsNullOrWhiteSpace($matches[1])) {
                    $lines[$i] = "$key=$(New-HexToken)"
                }
                break
            }
        }
        if (-not $matched) {
            $lines.Add("$key=$(New-HexToken)")
        }
    }

    [System.IO.File]::WriteAllText($envPath, (($lines -join "`n") + "`n"), $utf8NoBom)

    $certsDir = Join-Path $repoRoot 'infra\nginx\certs'
    New-Item -ItemType Directory -Force -Path $certsDir | Out-Null
    $keyPath = Join-Path $certsDir 'localhost.key'
    $crtPath = Join-Path $certsDir 'localhost.crt'

    function ConvertTo-Pem {
        param(
            [string]$Label,
            [byte[]]$Bytes
        )
        $b64 = [Convert]::ToBase64String($Bytes, [Base64FormattingOptions]::InsertLineBreaks) -replace "`r`n", "`n"
        return "-----BEGIN $Label-----`n$b64`n-----END $Label-----`n"
    }

    function New-DotNetSelfSignedCert {
        param(
            [string]$KeyOut,
            [string]$CertOut
        )
        $rsa = [System.Security.Cryptography.RSACng]::new(3072)
        try {
            $req = [System.Security.Cryptography.X509Certificates.CertificateRequest]::new(
                'CN=localhost',
                $rsa,
                [System.Security.Cryptography.HashAlgorithmName]::SHA256,
                [System.Security.Cryptography.RSASignaturePadding]::Pkcs1
            )
            $req.CertificateExtensions.Add(
                [System.Security.Cryptography.X509Certificates.X509BasicConstraintsExtension]::new($true, $false, 0, $false)
            )
            $san = [System.Security.Cryptography.X509Certificates.SubjectAlternativeNameBuilder]::new()
            $san.AddDnsName('localhost')
            $san.AddIpAddress([System.Net.IPAddress]::Loopback)
            $req.CertificateExtensions.Add($san.Build())

            $now = [DateTimeOffset]::UtcNow
            $cert = $req.CreateSelfSigned($now.AddMinutes(-5), $now.AddDays(90))
            try {
                $certDer = $cert.Export([System.Security.Cryptography.X509Certificates.X509ContentType]::Cert)
            } finally {
                $cert.Dispose()
            }
            $keyDer = $rsa.Key.Export([System.Security.Cryptography.CngKeyBlobFormat]::Pkcs8PrivateBlob)
            [System.IO.File]::WriteAllText($KeyOut, (ConvertTo-Pem -Label 'PRIVATE KEY' -Bytes $keyDer), $utf8NoBom)
            [System.IO.File]::WriteAllText($CertOut, (ConvertTo-Pem -Label 'CERTIFICATE' -Bytes $certDer), $utf8NoBom)
        } finally {
            $rsa.Dispose()
        }
    }

    if (-not (Test-Path $keyPath) -or -not (Test-Path $crtPath)) {
        $generatedWithOpenSsl = $false
        $openssl = Find-OpenSsl
        if ($openssl) {
            $prevNoPathConv = $env:MSYS_NO_PATHCONV
            $prevErrPref = $ErrorActionPreference
            $env:MSYS_NO_PATHCONV = '1'
            $ErrorActionPreference = 'Continue'
            try {
                & $openssl req -x509 -newkey rsa:3072 -nodes -days 90 -sha256 `
                    -subj '/CN=localhost' -addext 'subjectAltName=DNS:localhost,IP:127.0.0.1' `
                    -keyout $keyPath -out $crtPath 2>$null
                if ($LASTEXITCODE -eq 0 -and (Test-Path $keyPath) -and (Test-Path $crtPath)) {
                    $generatedWithOpenSsl = $true
                }
            } catch {
                $generatedWithOpenSsl = $false
            } finally {
                $ErrorActionPreference = $prevErrPref
                if ($null -eq $prevNoPathConv) {
                    Remove-Item Env:MSYS_NO_PATHCONV -ErrorAction SilentlyContinue
                } else {
                    $env:MSYS_NO_PATHCONV = $prevNoPathConv
                }
            }
        }
        if (-not $generatedWithOpenSsl) {
            New-DotNetSelfSignedCert -KeyOut $keyPath -CertOut $crtPath
        }
    }

    Write-Output 'Local configuration and development TLS certificate are ready.'
} finally {
    Pop-Location
}
