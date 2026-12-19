# Dice quién usa el puerto: 0 = esta bitácora ya está abierto, 1 = libre, 2 = otro programa.
param([int]$Puerto, [string]$Raiz)
$c = Get-NetTCPConnection -LocalPort $Puerto -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $c) { exit 1 }
$venv = (Join-Path $Raiz ".venv").TrimEnd("\") + "\"
$id = $c.OwningProcess
# En Windows el python del .venv lanza un proceso hijo; se revisa el proceso y su padre.
for ($i = 0; $i -lt 2 -and $id; $i++) {
    $p = Get-CimInstance Win32_Process -Filter "ProcessId=$id" -ErrorAction SilentlyContinue
    if (-not $p) { break }
    if ($p.ExecutablePath -and $p.ExecutablePath.StartsWith($venv, [StringComparison]::OrdinalIgnoreCase)) { exit 0 }
    $id = $p.ParentProcessId
}
exit 2
