$ErrorActionPreference = "Stop"

Write-Host "=== [STEP 1.1] Checking Free Disk Space on C: and E: ===" -ForegroundColor Cyan
if (-not (Test-Path "E:\")) { throw "Drive E:\ not found!" }
$cFree = [math]::Round((Get-PSDrive C).Free / 1GB, 2)
$eFree = [math]::Round((Get-PSDrive E).Free / 1GB, 2)
Write-Host "  Drive C: Free = $cFree GB | Drive E: Free = $eFree GB"
if ($eFree -lt 45) { throw "Drive E: needs at least 45 GB free (found $eFree GB)." }

$WslRoot   = "E:\DockerWSL"
$SwapDir   = "$WslRoot\swap"
$ExportDir = "$WslRoot\export_tmp"
$DistroDir = "$WslRoot\distros"
$LakeDir   = "$WslRoot\finops_data_lake"
foreach ($d in @($WslRoot, $SwapDir, $ExportDir, $DistroDir, $LakeDir)) {
    New-Item -ItemType Directory -Force -Path $d | Out-Null
}

Write-Host "`n=== [STEP 1.2] Pausing Native Windows DBMS Services to Free RAM/CPU ===" -ForegroundColor Cyan
Get-Service | Where-Object {
    $_.Status -eq "Running" -and ($_.Name -match "^(postgresql|MySQL|MariaDB|OracleService|OracleOraDB)")
} | ForEach-Object {
    Write-Host "  Stopping native Windows service: $($_.Name)" -ForegroundColor Yellow
    Stop-Service -Name $_.Name -Force -ErrorAction SilentlyContinue
}

Write-Host "`n=== [STEP 1.3] Writing .wslconfig (Pinning 8 vCPU, 26GB RAM & Swap on E:\) ===" -ForegroundColor Cyan
$WslCfgPath = Join-Path $env:USERPROFILE ".wslconfig"
$WslCfgText = @"
[wsl2]
memory=26GB
processors=8
swap=16GB
swapFile=E:\\DockerWSL\\swap\\wsl-swap.vhdx
pageReporting=true
"@
[System.IO.File]::WriteAllText($WslCfgPath, $WslCfgText, [System.Text.UTF8Encoding]::new($false))
Write-Host "  [OK] Updated $WslCfgPath"

$DockerExe = "C:\Program Files\Docker\Docker\Docker Desktop.exe"
if (-not (Test-Path $DockerExe)) {
    $AltDocker = "E:\Program Files\Docker\Docker\Docker Desktop.exe"
    if (Test-Path $AltDocker) { $DockerExe = $AltDocker }
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue) -and -not (Test-Path $DockerExe)) {
    throw "Docker Desktop is not installed yet. Install via: winget install -e --id Docker.DockerDesktop"
}

Write-Host "`n=== [STEP 1.4] Checking & Relocating Docker WSL2 Virtual Disks From C: to E: ===" -ForegroundColor Cyan
$LxssKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss"
$ToMove = @()
if (Test-Path $LxssKey) {
    Get-ChildItem $LxssKey | ForEach-Object {
        $p = Get-ItemProperty $_.PSPath
        if ($p.DistributionName -in @("docker-desktop", "docker-desktop-data") -and $p.BasePath -match "^(\\\\\?\\)?C:") {
            $ToMove += [PSCustomObject]@{ Name = $p.DistributionName; BasePath = $p.BasePath }
        }
    }
}

if ($ToMove.Count -gt 0) {
    Write-Host "  Found Docker WSL distro(s) on C: -> $($ToMove.Name -join ', '). Stopping Docker & relocating to E:\..." -ForegroundColor Yellow
    Get-Process "Docker Desktop","com.docker.backend","com.docker.service" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    wsl --shutdown
    Start-Sleep -Seconds 4

    foreach ($item in $ToMove) {
        $dName  = $item.Name
        $tarOut = Join-Path $ExportDir "$dName.tar"
        $dstDir = Join-Path $DistroDir $dName
        New-Item -ItemType Directory -Force -Path $dstDir | Out-Null

        Write-Host "  -> Exporting $dName to $tarOut (on E:\)..."
        wsl --export $dName $tarOut
        if (-not (Test-Path $tarOut) -or ((Get-Item $tarOut).Length -eq 0)) {
            throw "Export failed for $dName!"
        }
        Write-Host "  -> Unregistering $dName from C:\ and importing into $dstDir..."
        wsl --unregister $dName
        wsl --import $dName $dstDir $tarOut --version 2
        Remove-Item $tarOut -Force -ErrorAction SilentlyContinue
        Write-Host "  [OK] Relocated $dName -> $dstDir" -ForegroundColor Green
    }
} else {
    Write-Host "  [OK] No Docker WSL distros remain on C:\ (already on E:\ or clean)." -ForegroundColor Green
}

Write-Host "`n=== [STEP 1.5] Starting Docker Engine & Waiting for Readiness ===" -ForegroundColor Cyan
$dockerReady = $false
try {
    docker info *> $null
    if ($LASTEXITCODE -eq 0) { $dockerReady = $true }
} catch {}

if (-not $dockerReady -and (Test-Path $DockerExe)) {
    Start-Process -FilePath $DockerExe
    for ($i = 1; $i -le 30; $i++) {
        Start-Sleep -Seconds 3
        docker info *> $null
        if ($LASTEXITCODE -eq 0) { $dockerReady = $true; break }
        Write-Host "  ... waiting for Docker daemon ($($i*3)s) ..."
    }
}
if (-not $dockerReady) { throw "Docker daemon did not respond within 90s. Please ensure Docker Desktop is running." }

$cAfter = [math]::Round((Get-PSDrive C).Free / 1GB, 2)
$eAfter = [math]::Round((Get-PSDrive E).Free / 1GB, 2)
Write-Host "`n[STEP 1 COMPLETE] Docker Engine Ready! Drive C: Free = $cAfter GB | Drive E: Free = $eAfter GB" -ForegroundColor Green