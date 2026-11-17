# Calisan Ekran Kilit sureclerini (python.exe veya pythonw.exe) durdurur.
$surecler = Get-CimInstance Win32_Process |
    Where-Object { $_.Name -in @('python.exe', 'pythonw.exe', 'py.exe', 'pyw.exe') -and ($_.CommandLine -like '*ekran_kilit.py*' -or $_.CommandLine -like '*arayuz.pyw*') }

if (-not $surecler) {
    Write-Host "Calisan Ekran Kilit bulunamadi."
    exit 0
}

foreach ($s in $surecler) {
    Stop-Process -Id $s.ProcessId -Force -ErrorAction SilentlyContinue
    Write-Host "Durduruldu (PID $($s.ProcessId))"
}
