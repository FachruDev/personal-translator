# Pindahkan library + notebook ke Google Drive for Desktop, lalu arahkan collector ke sana.
# Jalankan dari folder ini:  powershell -ExecutionPolicy Bypass -File .\move-to-drive.ps1
# Opsional: -DriveRoot "H:\My Drive"

param([string]$DriveRoot = "")

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not $DriveRoot) {
    $names = @("My Drive", "Drive Saya", "Drive Saya ")
    foreach ($d in Get-PSDrive -PSProvider FileSystem) {
        foreach ($n in $names) {
            $p = Join-Path $d.Root $n
            if (Test-Path $p) { $DriveRoot = $p; break }
        }
        if ($DriveRoot) { break }
    }
    if (-not $DriveRoot) {
        foreach ($p in @("$env:USERPROFILE\Google Drive\My Drive", "$env:USERPROFILE\My Drive", "$env:USERPROFILE\Google Drive")) {
            if (Test-Path $p) { $DriveRoot = $p; break }
        }
    }
}
if (-not $DriveRoot) {
    Write-Host "Google Drive for Desktop tidak ditemukan. Jalankan ulang dengan -DriveRoot 'X:\My Drive'." -ForegroundColor Red
    Get-PSDrive -PSProvider FileSystem | Format-Table Name, Root, Description
    exit 1
}
Write-Host "Google Drive ditemukan: $DriveRoot" -ForegroundColor Green

$Target = Join-Path $DriveRoot "personal-translator"
$TargetLib = Join-Path $Target "library"
$TargetColab = Join-Path $Target "colab"
New-Item -ItemType Directory -Force -Path $TargetLib, $TargetColab | Out-Null

Write-Host "Menyalin notebook & pipeline..." -ForegroundColor Cyan
Copy-Item (Join-Path $Root "colab\*") $TargetColab -Recurse -Force

$LocalLib = Join-Path $Root "library"
if (Test-Path $LocalLib) {
    Write-Host "Menyalin library (bisa beberapa menit)..." -ForegroundColor Cyan
    Copy-Item (Join-Path $LocalLib "*") $TargetLib -Recurse -Force
}

Write-Host "Mengarahkan collector ke Drive..." -ForegroundColor Cyan
& (Join-Path $Root "setup.ps1") -LibraryDir $TargetLib

Write-Host ""
Write-Host "Selesai. Library: $TargetLib" -ForegroundColor Green
Write-Host "Tunggu ikon Google Drive di tray selesai sinkron, lalu buka di browser:" -ForegroundColor Green
Write-Host "  drive.google.com -> personal-translator -> colab -> translate.ipynb -> Buka dengan Google Colaboratory"
