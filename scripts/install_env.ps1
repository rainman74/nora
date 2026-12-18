param(
    [string]$Root = (Split-Path -Parent $PSScriptRoot),
    [switch]$Force,
    [switch]$SkipVenv,
    [switch]$SkipCerts
)

$ErrorActionPreference = 'Continue'
$Root = (Resolve-Path -LiteralPath $Root).Path
$APPPATH = Split-Path -Parent $Root

function Find-Uv {
    $cands = @()
    if ($env:NORA_UV) { $cands += $env:NORA_UV }
    $cmd = Get-Command uv.exe -ErrorAction SilentlyContinue
    if ($cmd) { $cands += $cmd.Source }
    if ($env:LOCALAPPDATA) { $cands += (Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links\uv.exe') }
    $cands += (Join-Path $APPPATH 'Python\Scripts\uv.exe')
    $cands += (Join-Path $APPPATH 'Comfy\ComfyUI\standalone-env\uv.exe')
    $best = $null
    $bestVersion = [version]'0.0.0'
    foreach ($c in ($cands | Where-Object { $_ } | Select-Object -Unique)) {
        if (-not (Test-Path -LiteralPath $c)) { continue }
        $line = & $c --version 2>$null | Select-Object -First 1
        if ($line -match 'uv\s+(\d+\.\d+\.\d+)') {
            $v = [version]$Matches[1]
            if ($v -gt $bestVersion) { $bestVersion = $v; $best = $c }
        }
    }
    if (-not $best) {
        Write-Host '[Nora] uv not found; trying official installation...'
        try {
            $installer = Join-Path $env:TEMP 'nora-uv-install.ps1'
            Invoke-WebRequest -UseBasicParsing 'https://astral.sh/uv/install.ps1' -OutFile $installer
            & powershell -NoProfile -ExecutionPolicy Bypass -File $installer
            foreach ($c in @((Join-Path $env:USERPROFILE '.local\bin\uv.exe'),
                              (Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links\uv.exe'))) {
                if (Test-Path -LiteralPath $c) { $best = $c; break }
            }
        } catch { }
    }
    if (-not $best) { throw 'uv was not found and could not be installed.' }
    Write-Host "[Nora] uv: $best ($bestVersion)"
    return $best
}

function Invoke-Native([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed ($LASTEXITCODE): $Exe $($Arguments -join ' ')"
    }
}

function Ensure-Runtime([string]$uv) {
    $pyRoot = Join-Path $Root 'python'
    $runtimeExe = Join-Path $pyRoot 'cpython-3.12.15-windows-x86_64-none\python.exe'
    if (-not (Test-Path -LiteralPath $runtimeExe)) {
        New-Item -ItemType Directory -Force -Path $pyRoot | Out-Null
        Write-Host '[Nora] Installing CPython 3.12.15 into python\ ...'
        Invoke-Native $uv @('python', 'install', '3.12.15', '--install-dir', $pyRoot, '--no-bin', '--no-registry')
    }
    if (-not (Test-Path -LiteralPath $runtimeExe)) {
        $found = Get-ChildItem -LiteralPath $pyRoot -Recurse -Filter python.exe -File -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -match 'cpython-3\.12\.15-windows-x86_64-none' } | Select-Object -First 1
        if (-not $found) { throw "CPython 3.12.15 is missing under $pyRoot" }
        $runtimeExe = $found.FullName
    }
    Write-Host "[Nora] CPython: $runtimeExe"
    return $runtimeExe
}

function Ensure-Cuda([string]$venvDir) {
    $cudaRoot = 'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA'
    $cudnnRoot = 'C:\Program Files\NVIDIA\CUDNN'
    if (-not (Test-Path -LiteralPath $cudaRoot)) {
        throw 'NVIDIA CUDA Toolkit is missing: C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA. Please install NVIDIA CUDA Toolkit 13.x.'
    }
    if (-not (Test-Path -LiteralPath $cudnnRoot)) {
        throw 'NVIDIA cuDNN SDK is missing: C:\Program Files\NVIDIA\CUDNN. Please install NVIDIA cuDNN SDK 9.x for CUDA 13.'
    }

    $cudaDirs = @(Get-ChildItem -LiteralPath $cudaRoot -Directory -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match '^v13\.' } |
        Sort-Object { try { [version]($_.Name.TrimStart('v')) } catch { [version]'0.0' } } -Descending)
    if ($cudaDirs.Count -eq 0) {
        throw 'No CUDA 13 installation found under C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA. Please install NVIDIA CUDA Toolkit 13.x.'
    }
    $cudaBin = $null
    foreach ($d in $cudaDirs) {
        foreach ($sub in @('bin\x64', 'bin')) {
            if (Test-Path -LiteralPath (Join-Path $d.FullName $sub)) { $cudaBin = Join-Path $d.FullName $sub; break }
        }
        if ($cudaBin) { break }
    }
    $cudaNames = @('cublas64_13.dll', 'cublasLt64_13.dll', 'cudart64_13.dll')
    foreach ($name in $cudaNames) {
        if (-not (Test-Path -LiteralPath (Join-Path $cudaBin $name))) {
            throw "CUDA 13 file missing from official toolkit: $cudaBin\\$name. Please install NVIDIA CUDA Toolkit 13.x completely."
        }
    }
    $nvrtc = Get-ChildItem -LiteralPath $cudaBin -Filter 'nvrtc64_13*.dll' -File -ErrorAction SilentlyContinue |
        Sort-Object Name -Descending | Select-Object -First 1
    $nvrtcBuiltins = Get-ChildItem -LiteralPath $cudaBin -Filter 'nvrtc-builtins64_13*.dll' -File -ErrorAction SilentlyContinue |
        Sort-Object Name -Descending | Select-Object -First 1
    if (-not $nvrtc -or -not $nvrtcBuiltins) {
        throw "CUDA 13 NVRTC files missing from official toolkit: $cudaBin (expected nvrtc64_13*.dll and nvrtc-builtins64_13*.dll). Please install NVIDIA CUDA Toolkit 13.x completely."
    }
    $cudaNames += @($nvrtc.Name, $nvrtcBuiltins.Name)

    $cudnnBins = @(Get-ChildItem -LiteralPath $cudnnRoot -Directory -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -eq 'x64' -and $_.Parent.Name -match '^13\.' -and $_.Parent.Parent.Name -eq 'bin' } |
        Sort-Object { try { [version]$_.Parent.Name } catch { [version]'0.0' } } -Descending)
    if ($cudnnBins.Count -eq 0) {
        throw 'No cuDNN SDK for CUDA 13 found under C:\Program Files\NVIDIA\CUDNN (expected: ...\bin\13.*\x64). Please install NVIDIA cuDNN SDK 9.x for CUDA 13.'
    }
    $cudnnBin = $cudnnBins[0].FullName
    $cudnnFiles = @(Get-ChildItem -LiteralPath $cudnnBin -Filter 'cudnn*.dll' -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -notlike '*tensor_ir*' })
    if ($cudnnFiles.Count -eq 0 -or -not (Test-Path -LiteralPath (Join-Path $cudnnBin 'cudnn64_9.dll'))) {
        throw "cuDNN DLLs are missing from the official SDK: $cudnnBin. Please install NVIDIA cuDNN SDK 9.x for CUDA 13."
    }

    $cuda = Join-Path $venvDir 'cuda'
    New-Item -ItemType Directory -Force -Path $cuda | Out-Null
    $sources = @()
    foreach ($name in $cudaNames) { $sources += Get-Item -LiteralPath (Join-Path $cudaBin $name) }
    $sources += $cudnnFiles
    foreach ($src in $sources) {
        $dst = Join-Path $cuda $src.Name
        $same = (Test-Path -LiteralPath $dst) -and ((Get-Item -LiteralPath $dst).Length -eq $src.Length)
        if (-not $same) {
            Copy-Item -LiteralPath $src.FullName -Destination $dst -Force
            Write-Host "[Nora] CUDA: $($src.Name) from official NVIDIA folder"
        }
    }
    Write-Host "[Nora] CUDA/cuDNN from official folders: $cudaBin + $cudnnBin"
}

function Ensure-TensorRT([string]$venvDir, [string]$venvPy) {
    $trt = Join-Path $venvDir 'Lib\site-packages\tensorrt_libs'
    if (-not (Test-Path -LiteralPath $trt)) { return }
    $generic = Join-Path $trt 'nvinfer_builder_resource_10.dll'
    if (Test-Path -LiteralPath $generic) { return }
    $arch = 'sm86'
    try {
        $line = & $venvPy -c "import torch; a,b=torch.cuda.get_device_capability(); print('sm%d%d' % (a,b))" 2>$null | Select-Object -Last 1
        if ($line -match '^sm\d+$') { $arch = $line.Trim() }
    } catch { }
    $src = Join-Path $trt "nvinfer_builder_resource_${arch}_10.dll"
    if (-not (Test-Path -LiteralPath $src)) { $src = Join-Path $trt 'nvinfer_builder_resource_sm86_10.dll' }
    if (Test-Path -LiteralPath $src) {
        Copy-Item -LiteralPath $src -Destination $generic -Force
        Write-Host "[Nora] TensorRT builder copy from $((Split-Path -Leaf $src))"
    }
}

function Ensure-Venv {
    $uv = Find-Uv
    $runtimeExe = Ensure-Runtime $uv
    $venvDir = Join-Path $Root 'venv'
    $venvPy = Join-Path $venvDir 'Scripts\python.exe'
    $venvPyW = Join-Path $venvDir 'Scripts\pythonw.exe'
    $requirements = Join-Path $PSScriptRoot 'requirements\venv.txt'

    if ($Force -and (Test-Path -LiteralPath $venvDir)) {
        Write-Host '[Nora] -Force: removing existing venv ...'
        Remove-Item -LiteralPath $venvDir -Recurse -Force
    }
    if (-not (Test-Path -LiteralPath $venvPy)) {
        if (Test-Path -LiteralPath $venvDir) {
            $children = @(Get-ChildItem -LiteralPath $venvDir -Force -ErrorAction SilentlyContinue)
            if ($children.Count -eq 0) { Remove-Item -LiteralPath $venvDir -Force }
        }
        Write-Host '[Nora] Creating venv ...'
        Invoke-Native $uv @('venv', '--python', $runtimeExe, $venvDir)
        Write-Host '[Nora] Installing 137 packages from scripts\requirements\venv.txt ...'
        Invoke-Native $uv @('pip', 'install', '--python', $venvPy, '--no-deps', '--prerelease=allow',
            '--index-strategy', 'unsafe-best-match', '--index-url', 'https://pypi.org/simple',
            '--extra-index-url', 'https://download.pytorch.org/whl/cu121', '-r', $requirements)
    } else {
        Write-Host '[Nora] venv exists - packages stay unchanged.'
    }

    $pythonNeeded = @('fastapi', 'uvicorn', 'httpx', 'cv2', 'playwright', 'torch', 'torchvision',
                      'torchaudio', 'tensorrt', 'onnxruntime', 'piper_tts')
    $check = "import fastapi, uvicorn, httpx, cv2, playwright, torch, torchvision, torchaudio, tensorrt, onnxruntime, piper_tts"
    & $venvPy -c $check 2>$null
    if ($LASTEXITCODE -ne 0) {
        throw 'venv is incomplete. Rebuild with -Force.'
    }
    if (-not (Test-Path -LiteralPath $venvPyW)) { throw "pythonw.exe missing: $venvPyW" }

    $siteTemplate = Join-Path $PSScriptRoot 'install_support\sitecustomize.py'
    $siteTarget = Join-Path $venvDir 'Lib\site-packages\sitecustomize.py'
    $needSite = -not (Test-Path -LiteralPath $siteTarget)
    if (-not $needSite) {
        $txt = Get-Content -LiteralPath $siteTarget -Raw -ErrorAction SilentlyContinue
        $needSite = ($txt -notmatch 'Runtime DLLs for onnxruntime-gpu/Piper')
    }
    if ($needSite) {
        Copy-Item -LiteralPath $siteTemplate -Destination $siteTarget -Force
        Write-Host '[Nora] sitecustomize.py (CUDA DLL search path) installed.'
    }
    Ensure-Cuda $venvDir
    Ensure-TensorRT $venvDir $venvPy
}

function Get-LanIp {
    $configPath = Join-Path $Root 'config\nora.json'
    $configured = ''
    try {
        if (Test-Path -LiteralPath $configPath) {
            $noraCfg = Get-Content -LiteralPath $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
            $configured = ([string]$noraCfg.server.tls.lan_ip).Trim()
        }
    } catch { }
    if ($configured) { return $configured }
    try {
        $route = Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' `
            -ErrorAction SilentlyContinue | Sort-Object RouteMetric, InterfaceMetric |
            Select-Object -First 1
        if ($route) {
            $addr = Get-NetIPAddress -InterfaceIndex $route.InterfaceIndex -AddressFamily IPv4 `
                -ErrorAction SilentlyContinue |
                Where-Object { $_.IPAddress -ne '127.0.0.1' -and $_.IPAddress -notlike '169.254.*' } |
                Select-Object -First 1 -ExpandProperty IPAddress
            if ($addr) { return [string]$addr }
        }
    } catch { }
    throw 'LAN-IP nicht ermittelbar. Bitte server.tls.lan_ip in config\nora.json setzen.'
}

function Ensure-Certs {
    $certs = Join-Path $Root 'certs'
    New-Item -ItemType Directory -Force -Path $certs | Out-Null
    $caKey = Join-Path $certs 'ca.key'; $caCrt = Join-Path $certs 'ca.crt'
    $serverKey = Join-Path $certs 'server.key'; $serverCrt = Join-Path $certs 'server.crt'
    $caSrl = Join-Path $certs 'ca.srl'
    $openssl = (Get-Command openssl.exe -ErrorAction SilentlyContinue | Select-Object -First 1).Source
    if (-not $openssl) { $openssl = Join-Path $APPPATH 'Commands\bin\openssl.exe' }
    if (-not (Test-Path -LiteralPath $openssl)) { throw 'openssl.exe not found (expected in PATH or under %APPPATH%\\Commands\\bin).' }

    if ((Test-Path -LiteralPath $caKey) -and (Test-Path -LiteralPath $caCrt) -and
        (Test-Path -LiteralPath $serverKey) -and (Test-Path -LiteralPath $serverCrt)) {
        if (-not (Test-Path -LiteralPath $caSrl)) {
            $serialLine = & $openssl x509 -in $serverCrt -noout -serial
            $serialHex = ($serialLine -replace '^serial=', '').Trim()
            $big = [System.Numerics.BigInteger]::Parse($serialHex, [Globalization.NumberStyles]::HexNumber)
            Set-Content -LiteralPath $caSrl -Value (($big + 1).ToString('X')) -Encoding Ascii -NoNewline
            Write-Host '[Nora] ca.srl restored from server certificate.'
        }
        Write-Host '[Nora] Certificates exist - unchanged.'
        return
    }

    Write-Host '[Nora] Certificates missing - creating CA and server certificate ...'
    $lanIp = Get-LanIp
    $conf = Join-Path $certs 'openssl.cnf'
    $ext = Join-Path $certs 'server.ext'
    @"
[ req ]
distinguished_name = dn
prompt = no

[ dn ]
CN = $lanIp
O = Nora
"@ | Set-Content -LiteralPath $conf -Encoding Ascii
    $externalDomain = ''
    try {
        $noraCfg = Get-Content -LiteralPath (Join-Path $Root 'config\nora.json') -Raw -Encoding UTF8 | ConvertFrom-Json
        $externalDomain = [string]$noraCfg.server.tls.external_domain
    } catch { }
    $sanLine = "subjectAltName=IP:$lanIp,IP:127.0.0.1,DNS:localhost,DNS:nora.local"
    if ($externalDomain) { $sanLine += ",DNS:$externalDomain" }
    $extContent = @"
basicConstraints=CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
$sanLine
"@
    Set-Content -LiteralPath $ext -Value $extContent -Encoding Ascii
    $oldConf = $env:OPENSSL_CONF
    $env:OPENSSL_CONF = $conf
    try {
        Remove-Item -LiteralPath $caSrl -Force -ErrorAction SilentlyContinue
        Invoke-Native $openssl @('req', '-x509', '-newkey', 'rsa:4096', '-days', '3650', '-nodes',
            '-keyout', $caKey, '-out', $caCrt, '-subj', '/CN=Nora Local CA/O=Nora',
            '-addext', 'basicConstraints=critical,CA:TRUE', '-addext', 'keyUsage=critical,keyCertSign,cRLSign')
        Invoke-Native $openssl @('req', '-newkey', 'rsa:2048', '-nodes', '-keyout', $serverKey,
            '-out', (Join-Path $certs 'server.csr'), '-subj', "/CN=$lanIp/O=Nora")
        Invoke-Native $openssl @('x509', '-req', '-in', (Join-Path $certs 'server.csr'), '-CA', $caCrt,
            '-CAkey', $caKey, '-CAcreateserial', '-out', $serverCrt, '-days', '825', '-sha256',
            '-extfile', $ext)
        Remove-Item -LiteralPath (Join-Path $certs 'server.csr') -Force -ErrorAction SilentlyContinue
    } finally {
        $env:OPENSSL_CONF = $oldConf
    }
    $setup = Join-Path $Root 'web\nora-setup'
    if (Test-Path -LiteralPath (Join-Path $setup 'index.html')) {
        Copy-Item -LiteralPath $caCrt -Destination (Join-Path $setup 'nora-ca.crt') -Force
        $zip = Join-Path $Root 'web\nora-setup.zip'
        Compress-Archive -Path (Join-Path $setup '*') -DestinationPath $zip -Force
        Write-Host '[Nora] Setup certificate and nora-setup.zip updated.'
    }
    Write-Host '[Nora] Certificates created.'
}

try {
    Write-Host "[Nora] Installer root: $Root"
    if (-not $SkipVenv) { Ensure-Venv }
    if (-not $SkipCerts) { Ensure-Certs }
    Write-Host '[Nora] Installation complete.'
    exit 0
} catch {
    Write-Host "[Nora] ERROR: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
