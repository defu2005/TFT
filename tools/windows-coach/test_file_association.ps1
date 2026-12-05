# Probe the image's existing .pyw association without changing the registry.
$ErrorActionPreference = 'Stop'
Add-Type @'
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class CoachAssociation {
    [DllImport("Shlwapi.dll", CharSet=CharSet.Unicode)]
    public static extern int AssocQueryString(uint flags, uint kind, string assoc, string extra,
        StringBuilder result, ref uint length);
    [DllImport("User32.dll", CharSet=CharSet.Unicode)]
    public static extern int GetClassName(IntPtr window, StringBuilder result, int length);
}
'@
$buffer = [System.Text.StringBuilder]::new(1024)
[uint32]$length = $buffer.Capacity
$code = [CoachAssociation]::AssocQueryString(0, 2, '.pyw', 'open', $buffer, [ref]$length)
if ($code -ne 0 -or [IO.Path]::GetFileName($buffer.ToString()) -notin @('pyw.exe', 'pythonw.exe')) {
    Write-Output 'PYW_ASSOCIATION_SKIP: no existing Python windowed .pyw open handler on this image'
    exit 0
}

$entry = (Resolve-Path (Join-Path $PSScriptRoot '..\..\TFT Coach.pyw')).Path
# Start-Process on the document uses the shell open verb, not a direct python command.
$launcher = Start-Process -FilePath $entry -Verb Open -PassThru
$owned = @{ $launcher.Id = $launcher }
$deadline = [DateTime]::UtcNow.AddSeconds(12)
try {
    while ([DateTime]::UtcNow -lt $deadline) {
        foreach ($parent in @($owned.Keys)) {
            foreach ($child in (Get-CimInstance Win32_Process -Filter "ParentProcessId=$parent")) {
                $process = Get-Process -Id $child.ProcessId -ErrorAction SilentlyContinue
                if ($process) { $owned[$process.Id] = $process }
            }
        }
        foreach ($process in @($owned.Values)) {
            $process.Refresh()
            if ($process.HasExited -or $process.MainWindowTitle -ne 'TFT Coach') { continue }
            $class = [System.Text.StringBuilder]::new(256)
            [void][CoachAssociation]::GetClassName($process.MainWindowHandle, $class, $class.Capacity)
            if ($class.ToString() -notlike 'Tk*') { continue }
            if (-not $process.CloseMainWindow() -or -not $process.WaitForExit(5000)) {
                throw 'TFT Coach did not close after shell-open probe'
            }
            Write-Output 'PYW_ASSOCIATION_PASS: shell Open reached the default simulation Tk window'
            exit 0
        }
        Start-Sleep -Milliseconds 150
    }
    throw 'Python .pyw open handler exists, but TFT Coach Tk window did not appear'
} finally {
    foreach ($process in @($owned.Values)) {
        if (-not $process.HasExited) { Stop-Process -InputObject $process -ErrorAction SilentlyContinue }
    }
}
