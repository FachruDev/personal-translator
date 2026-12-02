# Setup sekali jalan untuk collector personal-translator (Windows)
# Jalankan di PowerShell dari folder ini:
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1
# Opsional: -LibraryDir "G:\My Drive\personal-translator\library"

param(
    [string]$LibraryDir = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Collector = Join-Path $Root "collector"
$Venv = Join-Path $Collector ".venv"
$Py = Join-Path $Venv "Scripts\python.exe"

Write-Host "== 1. Virtualenv Python ==" -ForegroundColor Cyan
if (-not (Test-Path $Py)) {
    python -m venv $Venv
}
& $Py -m pip install --upgrade pip -q
& $Py -m pip install -r (Join-Path $Collector "requirements.txt") -q

Write-Host "== 2. Browser Chromium untuk Playwright ==" -ForegroundColor Cyan
& $Py -m playwright install chromium

Write-Host "== 3. Lokasi library (hasil gambar) ==" -ForegroundColor Cyan
if (-not $LibraryDir) {
    foreach ($d in Get-PSDrive -PSProvider FileSystem) {
        foreach ($n in @("My Drive", "Drive Saya")) {
            $c = Join-Path $d.Root $n
            if ((Test-Path $c) -and -not $LibraryDir) { $LibraryDir = Join-Path $c "personal-translator\library" }
        }
    }
}
if (-not $LibraryDir) {
    $LibraryDir = Join-Path $Root "library"
    Write-Host "Google Drive for Desktop tidak ditemukan. Library disimpan lokal: $LibraryDir" -ForegroundColor Yellow
    Write-Host "Nanti bisa dipindah dengan menjalankan ulang: .\setup.ps1 -LibraryDir 'G:\My Drive\personal-translator\library'" -ForegroundColor Yellow
}
if ($LibraryDir -match '\.(exe|py|ps1)$' -or (Test-Path $LibraryDir -PathType Leaf)) {
    Write-Host "LibraryDir tidak valid: $LibraryDir (harus folder). Jalankan setiap perintah di baris terpisah." -ForegroundColor Red
    exit 1
}
New-Item -ItemType Directory -Force -Path $LibraryDir | Out-Null
Write-Host "Library: $LibraryDir" -ForegroundColor Green

Write-Host "== 4. Daftarkan MCP server ke Claude desktop ==" -ForegroundColor Cyan
$CfgDir = Join-Path $env:APPDATA "Claude"
$CfgPath = Join-Path $CfgDir "claude_desktop_config.json"
New-Item -ItemType Directory -Force -Path $CfgDir | Out-Null
if (Test-Path $CfgPath) {
    Copy-Item $CfgPath "$CfgPath.bak" -Force
    $raw = Get-Content $CfgPath -Raw
    if ([string]::IsNullOrWhiteSpace($raw)) { $cfg = [pscustomobject]@{} } else { $cfg = $raw | ConvertFrom-Json }
} else {
    $cfg = [pscustomobject]@{}
}
if (-not ($cfg.PSObject.Properties.Name -contains "mcpServers")) {
    $cfg | Add-Member -NotePropertyName mcpServers -NotePropertyValue ([pscustomobject]@{})
}
$server = [pscustomobject]@{
    command = $Py
    args    = @((Join-Path $Collector "server.py"))
    env     = [pscustomobject]@{ LIBRARY_DIR = $LibraryDir; PYTHONIOENCODING = "utf-8" }
}
if ($cfg.mcpServers.PSObject.Properties.Name -contains "personal-translator") {
    $cfg.mcpServers."personal-translator" = $server
} else {
    $cfg.mcpServers | Add-Member -NotePropertyName "personal-translator" -NotePropertyValue $server
}
$json = $cfg | ConvertTo-Json -Depth 20
[System.IO.File]::WriteAllText($CfgPath, $json, (New-Object System.Text.UTF8Encoding($false)))
Write-Host "Tertulis: $CfgPath (cadangan: $CfgPath.bak)" -ForegroundColor Green

Write-Host ""
Write-Host "Selesai. Tutup Claude desktop sepenuhnya (termasuk dari system tray), lalu buka lagi." -ForegroundColor Green
Write-Host "Tes manual tanpa Claude:" -ForegroundColor Green
Write-Host "  `$env:LIBRARY_DIR='$LibraryDir'; & '$Py' collector\cli.py 'URL_CHAPTER' --show"
