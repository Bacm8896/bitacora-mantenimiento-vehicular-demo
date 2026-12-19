# Crea en el escritorio los accesos directos del Bitácora vehicular (normal y demostración).
$raiz = Split-Path -Parent $PSScriptRoot
$escritorio = [Environment]::GetFolderPath("Desktop")
$shell = New-Object -ComObject WScript.Shell
$accesos = @(
    @{ Nombre = "Bitácora vehicular"; Argumentos = "" ; Icono = 21 },
    @{ Nombre = "Bitácora vehicular (demostración)"; Argumentos = "demo"; Icono = 23 }
)
foreach ($a in $accesos) {
    $lnk = $shell.CreateShortcut((Join-Path $escritorio "$($a.Nombre).lnk"))
    $lnk.TargetPath = Join-Path $raiz "iniciar.bat"
    $lnk.Arguments = $a.Argumentos
    $lnk.WorkingDirectory = $raiz
    $lnk.IconLocation = "$env:SystemRoot\System32\shell32.dll,$($a.Icono)"
    $lnk.WindowStyle = 7          # minimizada: la ventana negra no estorba
    $lnk.Save()
}
Write-Host " Accesos directos creados en el escritorio."
