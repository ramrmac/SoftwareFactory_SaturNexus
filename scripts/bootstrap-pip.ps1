[CmdletBinding()]
param(
    [string]$PythonPath = "python"
)

$ErrorActionPreference = "Stop"

if (-not (Get-Command "curl.exe" -ErrorAction SilentlyContinue)) {
    throw "curl.exe is required to bootstrap pip using Windows TLS."
}

$curlVersion = & curl.exe --version
if ($LASTEXITCODE -ne 0 -or $curlVersion[0] -notmatch "\bSchannel\b") {
    throw "curl.exe must use Windows Schannel so downloads use Windows certificate validation."
}

$pythonVersion = & $PythonPath --version
if ($LASTEXITCODE -ne 0) {
    throw "Could not run Python at '$PythonPath'."
}
Write-Host "Using Windows Schannel for TLS"
Write-Host "Using $pythonVersion"

$tempDirectory = Join-Path $env:TEMP ("pip-bootstrap-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $tempDirectory | Out-Null

try {
    $metadataPath = Join-Path $tempDirectory "pip.json"
    & curl.exe --fail --location --silent --show-error --max-time 30 `
        --output $metadataPath "https://pypi.org/pypi/pip/json"
    if ($LASTEXITCODE -ne 0) {
        throw "Windows TLS could not retrieve pip metadata from PyPI."
    }

    $metadata = Get-Content -LiteralPath $metadataPath -Raw | ConvertFrom-Json
    $wheel = $metadata.urls |
        Where-Object { $_.filename -match '^pip-[0-9].*-py3-none-any\.whl$' -and -not $_.yanked } |
        Select-Object -First 1

    if ($null -eq $wheel) {
        throw "PyPI did not provide a non-yanked universal pip wheel."
    }

    $wheelUri = [Uri]$wheel.url
    if ($wheelUri.Scheme -ne "https" -or $wheelUri.Host -ne "files.pythonhosted.org") {
        throw "PyPI returned an unexpected pip wheel URL."
    }

    if ($wheel.digests.sha256 -notmatch '^[0-9a-fA-F]{64}$') {
        throw "PyPI did not provide a valid SHA-256 digest for the pip wheel."
    }

    $wheelPath = Join-Path $tempDirectory $wheel.filename
    & curl.exe --fail --location --silent --show-error --max-time 120 `
        --output $wheelPath $wheel.url
    if ($LASTEXITCODE -ne 0) {
        throw "Windows TLS could not retrieve the pip wheel."
    }

    $actualDigest = (Get-FileHash -LiteralPath $wheelPath -Algorithm SHA256).Hash
    if ($actualDigest -ne $wheel.digests.sha256) {
        throw "The pip wheel SHA-256 does not match the digest from PyPI metadata."
    }

    & $PythonPath -m pip install --no-index --no-deps $wheelPath
    if ($LASTEXITCODE -ne 0) {
        throw "Could not install the verified pip wheel."
    }

    & $PythonPath -m pip --version
    if ($LASTEXITCODE -ne 0) {
        throw "The pip installation completed but its version check failed."
    }
}
finally {
    Remove-Item -LiteralPath $tempDirectory -Recurse -Force -ErrorAction SilentlyContinue
}
