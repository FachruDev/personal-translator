# Setup sekali jalan engine personal-translator (Windows).
# Jalankan di PowerShell dari folder repo:
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1
# Opsi:
#   -NoRegister   jangan ubah config Claude desktop (hanya pasang engine)
#   -Autostart    daftarkan worker agar berjalan otomatis saat login Windows (Task Scheduler)
#   -RemoveAutostart  hapus pendaftaran autostart

param(
    [switch]$NoRegister,
    [switch]$Autostart,
    [switch]$RemoveAutostart
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Engine = Join-Path $Root "engine"
$Venv = Join-Path $Engine ".venv"
$Py = Join-Path $Venv "Scripts\python.exe"
$Pyw = Join-Path $Venv "Scripts\pythonw.exe"
$TaskName = "personal-translator worker"

if ($RemoveAutostart) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Autostart worker dihapus." -ForegroundColor Green
    exit 0
}

Write-Host "== 1. Virtualenv engine ==" -ForegroundColor Cyan
if (-not (Test-Path $Py)) {
    python -m venv $Venv
}
& $Py -c "import sys; assert sys.version_info >= (3, 11), 'Butuh Python 3.11+'"
& $Py -m pip install --upgrade pip -q
& $Py -m pip install -q -e "$Engine[collect,kaggle,dev]"

Write-Host "== 2. Browser Chromium untuk Playwright ==" -ForegroundColor Cyan
& $Py -m playwright install chromium

Write-Host "== 3. Data lokal (profil browser, font) ==" -ForegroundColor Cyan
$DataDir = & $Py -c "from pt import config; print(config.data_dir())"
New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
$OldProfile = Join-Path $Root "collector\.browser-profile"
$NewProfile = Join-Path $DataDir "browser-profile"
if ((Test-Path $OldProfile) -and -not (Test-Path $NewProfile)) {
    Copy-Item $OldProfile $NewProfile -Recurse   # cookie verifikasi situs ikut terbawa
    Write-Host "Profil browser lama disalin ke $NewProfile"
}
$OldFonts = Join-Path $Root "collector\fonts"
$NewFonts = Join-Path $DataDir "fonts"
if ((Test-Path $OldFonts) -and -not (Test-Path $NewFonts)) {
    Copy-Item $OldFonts $NewFonts -Recurse
}
Write-Host "Data lokal: $DataDir" -ForegroundColor Green

Write-Host "== 4. Database (migrasi + pemilik) ==" -ForegroundColor Cyan
if (-not (Test-Path (Join-Path $Root ".env"))) {
    Write-Host ".env belum ada di $Root. Isi dulu (lihat README), lalu jalankan ulang." -ForegroundColor Red
    exit 1
}
& $Py -m pt.cli init

if (-not $NoRegister) {
    Write-Host "== 5. Daftarkan MCP server ke Claude desktop ==" -ForegroundColor Cyan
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
        args    = @("-m", "pt.mcp_server")
        env     = [pscustomobject]@{ PYTHONIOENCODING = "utf-8" }
    }
    if ($cfg.mcpServers.PSObject.Properties.Name -contains "personal-translator") {
        $cfg.mcpServers."personal-translator" = $server
    } else {
        $cfg.mcpServers | Add-Member -NotePropertyName "personal-translator" -NotePropertyValue $server
    }
    $json = $cfg | ConvertTo-Json -Depth 20
    [System.IO.File]::WriteAllText($CfgPath, $json, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host "Tertulis: $CfgPath (cadangan: $CfgPath.bak)" -ForegroundColor Green
}

if ($Autostart) {
    Write-Host "== 6. Autostart worker saat login ==" -ForegroundColor Cyan
    $action = New-ScheduledTaskAction -Execute $Pyw -Argument "-m pt.cli worker --background" -WorkingDirectory $Root
    $logon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    # juga saat layar dibuka kuncinya (setelah sleep/lock): --background tidak berbuat apa-apa bila worker hidup
    $cls = Get-CimClass -Namespace ROOT\Microsoft\Windows\TaskScheduler -ClassName MSFT_TaskSessionStateChangeTrigger
    $unlock = New-CimInstance -CimClass $cls -ClientOnly -Property @{ StateChange = 8; UserId = "$env:USERDOMAIN\$env:USERNAME"; Enabled = $true }
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit 0 -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger @($logon, $unlock) -Settings $settings -Force | Out-Null
    Write-Host "Worker berjalan otomatis saat login & saat layar dibuka (hapus: .\setup.ps1 -RemoveAutostart)." -ForegroundColor Green
}

Write-Host ""
Write-Host "Selesai." -ForegroundColor Green
if (-not $NoRegister) {
    Write-Host "Tutup Claude desktop sepenuhnya (termasuk dari system tray), lalu buka lagi." -ForegroundColor Green
}
Write-Host "Coba:  & '$Py' -m pt.cli status"
