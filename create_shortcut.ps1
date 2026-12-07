$ErrorActionPreference = "Stop"

$AppDir = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
$MainPy = Join-Path $AppDir "main.py"
$IconPath = Join-Path $AppDir "assets\tasklock.ico"

if (-not (Test-Path $MainPy)) {
    throw "Could not find main.py at $MainPy"
}

$TargetExe = $null
$PythonCmd = Get-Command python.exe -ErrorAction SilentlyContinue
if ($PythonCmd) {
    $RealPython = & $PythonCmd.Source -c "import sys; print(sys.executable)" 2>$null
    if ($RealPython -and (Test-Path $RealPython)) {
        $SiblingPythonW = Join-Path (Split-Path $RealPython -Parent) "pythonw.exe"
        if (Test-Path $SiblingPythonW) {
            $TargetExe = $SiblingPythonW
        } else {
            $TargetExe = $RealPython
        }
    }
}
if (-not $TargetExe) {
    $PythonWCmd = Get-Command pythonw.exe -ErrorAction SilentlyContinue
    if ($PythonWCmd) {
        $TargetExe = $PythonWCmd.Source
    } elseif ($PythonCmd) {
        $TargetExe = $PythonCmd.Source
    }
}
if (-not $TargetExe) {
    throw "Neither pythonw.exe nor python.exe was found on PATH."
}

$DesktopDir = [Environment]::GetFolderPath('Desktop')
$ShortcutPath = Join-Path $DesktopDir "TaskLock.lnk"

$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $TargetExe
$Shortcut.Arguments = "`"$MainPy`""
$Shortcut.WorkingDirectory = $AppDir
if (Test-Path $IconPath) {
    $Shortcut.IconLocation = "$IconPath,0"
}
$Shortcut.Description = "TaskLock Desktop - Daily Task Blocker"
$Shortcut.Save()

Write-Output "Created shortcut: $ShortcutPath"
Write-Output "  TargetPath       : $($Shortcut.TargetPath)"
Write-Output "  Arguments        : $($Shortcut.Arguments)"
Write-Output "  WorkingDirectory : $($Shortcut.WorkingDirectory)"
Write-Output "  IconLocation     : $($Shortcut.IconLocation)"
