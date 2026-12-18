# Run Lynx on the Windows host so the USB Bluetooth dongle is visible.
# Docker Desktop cannot pass that radio into the Linux recorder container.
$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $dir

function Find-Python {
    try {
        $out = & py -3 -c "import sys; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $out) { return $out.Trim() }
    } catch { }
    try {
        $out = & python -c "import sys; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $out) { return $out.Trim() }
    } catch { }
    return $null
}

$python = Find-Python
if (-not $python) {
    throw "No Python on PATH. Install Python 3 on this PC so Lynx can use the Bluetooth dongle."
}

$venv = Join-Path $dir ".venv-lynx"
$venvPython = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    Write-Host "Creating Lynx venv with $python"
    & $python -m venv $venv
    & $venvPython -m pip install --upgrade pip
    & $venvPython -m pip install -r (Join-Path $dir "requirements-lynx.txt")
}

Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -and $_.CommandLine -match "lynx_recorder\.py" } |
    ForEach-Object {
        Write-Host "Stopping old Lynx PID $($_.ProcessId)"
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    }

$log = Join-Path $dir "lynx-host.log"
Write-Host "Starting Lynx with host Bluetooth -> $log"
Start-Process -FilePath $venvPython -ArgumentList @("-u", "lynx_recorder.py") -WorkingDirectory $dir -RedirectStandardOutput $log -RedirectStandardError $log -WindowStyle Hidden
Start-Sleep -Seconds 3
Get-Content $log -Tail 30 -ErrorAction SilentlyContinue
