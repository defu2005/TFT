#requires -Version 5.1
<#
  Smoke test capture/OCR HUD bang scripts/hud-reader.py san co.

  Khong sua reader, khong doc bo nho game, khong chen input, khong cai
  hoac mo client, khong dung tai khoan. Log mac dinh chi la mot JSON
  tom tat: version, trang thai, do tre, khung den.
#>
[CmdletBinding()]
param(
  [ValidateSet('Live', 'Fixture', 'Classify', 'TimeoutProbe', 'QuoteProbe')]
  [string]$Mode = 'Live',
  [string]$RepoRoot = '',
  [string]$FixturePath = '',
  [string]$ManifestPath = '',
  [string]$SummaryPath = '',
  [string]$WorkRoot = '',
  [string]$PidPath = '',
  [string]$QuotePath = '',
  [int]$TimeoutSec = 20,
  [int]$Samples = 1,
  [double]$Interval = 0.25,
  [int]$BlackLumaMax = 8,
  [string]$Python = '',
  [string]$Tesseract = 'tesseract',
  [ValidateSet('window', 'screen')]
  [string]$Capture = 'window'
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if (Get-Variable -Name PSNativeCommandUseErrorActionPreference -ErrorAction SilentlyContinue) {
  $PSNativeCommandUseErrorActionPreference = $false
}
try {
  [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
} catch {
}

$script:Procs = @()
$script:Work = ''
$script:RepoRoot = ''
$script:PythonExe = ''
$script:DetailOverride = @{}
$script:ProbeSource = @'
import json
import os
import sys


def main():
    reader, backend, limit_text = sys.argv[1], sys.argv[2], sys.argv[3]
    limit = int(limit_text)
    root = os.path.dirname(os.path.abspath(reader))
    if root not in sys.path:
        sys.path.insert(0, root)
    import importlib.util
    spec = importlib.util.spec_from_file_location("hud_reader_live", reader)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    capture = module.WindowCapture(backend)
    image = capture.read()
    if image is None:
        payload = {"available": False, "black": None, "error": None}
    else:
        histogram = image.convert("L").histogram()
        total = sum(histogram)
        if total == 0:
            mean = 0
        else:
            mean = sum(index * count for index, count in enumerate(histogram)) / float(total)
        payload = {"available": True, "black": bool(mean < limit), "error": None}
    json.dump(payload, sys.stdout)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        json.dump({"available": False, "black": None, "error": "probe-failed"}, sys.stdout)
'@

function New-Result([string]$ModeName) {
  return @{
    Mode = $ModeName
    Status = 'fail'
    ExitCode = 3
    LiveClient = 'NOT_RUN'
    Checks = [ordered]@{}
    Samples = 0
    CaptureMs = New-Object System.Collections.Generic.List[double]
    RecognitionMs = New-Object System.Collections.Generic.List[double]
    EndToEndMs = New-Object System.Collections.Generic.List[double]
    Frames = @{ total = 0; black = 0; unavailable = 0; hudDetected = 0 }
    TimedOut = $false
    Cleaned = $false
    PythonVersion = $null
    TesseractVersion = $null
    FfmpegVersion = $null
  }
}

function New-Check([string]$Status, [string]$Detail) {
  return [pscustomobject]@{ status = $Status; detail = $Detail }
}

function Protect-Text([string]$Text) {
  if ([string]::IsNullOrEmpty($Text)) { return '' }
  $clean = $Text -replace '(?i)[A-Z]:\\Users\\[^\\\s"]+', '...'
  $clean = $clean -replace '(?i)/home/[^/\s"]+', '...'
  $clean = $clean -replace '(?i)/Users/[^/\s"]+', '...'
  if ($clean -match '(?i)DoNotLog|iVBOR|data:image|privateNote|Riot') { return 'da loc' }
  return $clean
}

function Escape-Json {
  param($Text)
  if ($null -eq $Text) { return 'null' }
  $Text = [string]$Text
  $builder = New-Object System.Text.StringBuilder
  [void]$builder.Append('"')
  foreach ($ch in $Text.ToCharArray()) {
    $code = [int]$ch
    if ($ch -eq '\') { [void]$builder.Append('\\') }
    elseif ($ch -eq '"') { [void]$builder.Append('\"') }
    elseif ($ch -eq "`n") { [void]$builder.Append('\n') }
    elseif ($ch -eq "`r") { [void]$builder.Append('\r') }
    elseif ($ch -eq "`t") { [void]$builder.Append('\t') }
    elseif ($code -lt 32) { [void]$builder.Append(('\u{0:x4}' -f $code)) }
    else { [void]$builder.Append($ch) }
  }
  [void]$builder.Append('"')
  return $builder.ToString()
}

function Format-Bool([bool]$Value) {
  if ($Value) { return 'true' }
  return 'false'
}

function Format-NullableNumber($Value) {
  if ($null -eq $Value) { return 'null' }
  return ([double]$Value).ToString('0.####', [Globalization.CultureInfo]::InvariantCulture)
}

function Format-Check($Check) {
  $detail = Protect-Text ([string]$Check.detail)
  return '{"status":' + (Escape-Json ([string]$Check.status)) + ',"detail":' + (Escape-Json $detail) + '}'
}

function ConvertTo-CommandLineArgument([string]$Value) {
  if ($null -eq $Value) { $Value = '' }
  if ($Value.Length -eq 0) { return '""' }
  $needsQuote = $Value -match '[\s"]' -or $Value.EndsWith('\')
  if (-not $needsQuote) { return $Value }
  $escaped = $Value -replace '(\\*)"', '$1$1\"'
  $escaped = $escaped -replace '(\\+)$', '$1$1'
  return '"' + $escaped + '"'
}

function Stop-ProcessTree([int]$ProcessId) {
  if ($env:OS -eq 'Windows_NT') {
    & taskkill.exe /F /T /PID $ProcessId 1>$null 2>$null
    return
  }
  try { Stop-Process -Id $ProcessId -Force -ErrorAction SilentlyContinue } catch { }
}

function Stop-TrackedProcesses {
  foreach ($proc in @($script:Procs)) {
    try {
      if ($proc -and -not $proc.HasExited) { Stop-ProcessTree $proc.Id }
    } catch { }
  }
}

function Invoke-Bounded {
  param(
    [Parameter(Mandatory = $true)][string]$FilePath,
    [string[]]$ArgumentList = @(),
    [int]$TimeoutSec = 20,
    [string]$WorkingDirectory = ''
  )
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName = $FilePath
  $psi.UseShellExecute = $false
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $psi.CreateNoWindow = $true
  if (-not [string]::IsNullOrWhiteSpace($WorkingDirectory)) {
    $psi.WorkingDirectory = $WorkingDirectory
  }
  if ($null -ne $psi.PSObject.Properties['ArgumentList']) {
    foreach ($arg in $ArgumentList) { [void]$psi.ArgumentList.Add($arg) }
  } else {
    $quoted = @()
    foreach ($arg in $ArgumentList) { $quoted += (ConvertTo-CommandLineArgument $arg) }
    $psi.Arguments = $quoted -join ' '
  }
  $proc = New-Object System.Diagnostics.Process
  $proc.StartInfo = $psi
  [void]$proc.Start()
  $script:Procs += $proc
  $outTask = $proc.StandardOutput.ReadToEndAsync()
  $errTask = $proc.StandardError.ReadToEndAsync()
  $finished = $proc.WaitForExit($TimeoutSec * 1000)
  if (-not $finished) {
    Stop-ProcessTree $proc.Id
    try { [void]$proc.WaitForExit(5000) } catch { }
  } else {
    try { [void]$proc.WaitForExit() } catch { }
  }
  $stdout = ''
  $stderr = ''
  if ($outTask.Wait(2000)) { $stdout = [string]$outTask.Result }
  if ($errTask.Wait(2000)) { $stderr = [string]$errTask.Result }
  $code = $null
  if ($proc.HasExited) {
    try { $code = $proc.ExitCode } catch { $code = $null }
  }
  return [pscustomobject]@{
    TimedOut = (-not $finished)
    ExitCode = $code
    Stdout = $stdout
    Stderr = $stderr
    Process = $proc
  }
}

function Get-JsonField($Obj, [string]$Name) {
  if ($null -eq $Obj) { return $null }
  $prop = $Obj.PSObject.Properties[$Name]
  if ($null -eq $prop) { return $null }
  return $prop.Value
}

function Get-LastJsonLine([string]$Text) {
  if ([string]::IsNullOrWhiteSpace($Text)) { return '' }
  $found = ''
  foreach ($line in ($Text -split '\r?\n')) {
    $trim = $line.Trim()
    if ($trim.StartsWith('{')) { $found = $trim }
  }
  return $found
}

function Get-RequiredDouble($Obj, [string]$Name) {
  $value = Get-JsonField $Obj $Name
  if ($null -eq $value) { throw 'not-number' }
  $number = 0.0
  $ok = [double]::TryParse([string]$value, [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$number)
  if (-not $ok) { throw 'not-number' }
  return $number
}

function Get-OptionalDouble($Obj, [string]$Name) {
  $value = Get-JsonField $Obj $Name
  if ($null -eq $value) { return $null }
  $number = 0.0
  $ok = [double]::TryParse([string]$value, [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$number)
  if (-not $ok) { return $null }
  return $number
}

function Get-RequiredBool($Obj, [string]$Name) {
  $value = Get-JsonField $Obj $Name
  if ($value -isnot [bool]) { throw 'not-bool' }
  return [bool]$value
}

function Test-UnavailableRecord($Obj) {
  $resolution = Get-JsonField $Obj 'resolution'
  $errorValue = Get-JsonField $Obj 'error'
  $missingImage = $null -eq $resolution
  $hasError = $null -ne $errorValue -and -not [string]::IsNullOrWhiteSpace([string]$errorValue)
  return ($missingImage -or $hasError)
}

function Reset-Samples {
  $script:Result.Samples = 0
  $script:Result.CaptureMs = New-Object System.Collections.Generic.List[double]
  $script:Result.RecognitionMs = New-Object System.Collections.Generic.List[double]
  $script:Result.EndToEndMs = New-Object System.Collections.Generic.List[double]
  $script:Result.Frames = @{ total = 0; black = 0; unavailable = 0; hudDetected = 0 }
}

function Set-AllChecks([string]$Status, [string]$Detail) {
  foreach ($name in @('platform', 'python', 'pillow', 'pywin32', 'tesseract', 'ffmpeg', 'ffprobe', 'client', 'capture')) {
    $script:Result.Checks[$name] = New-Check $Status $Detail
  }
}

function Add-Presence($Checks, [string]$Name, [string]$State, [string]$PresentDetail, [string]$MissingDetail, [bool]$MissingIsSkip) {
  if ($State -eq 'present') {
    $Checks[$Name] = New-Check 'pass' $PresentDetail
    return
  }
  if ($State -eq 'not-probed') {
    $Checks[$Name] = New-Check 'skip' 'Chưa dò'
    return
  }
  if ($MissingIsSkip) {
    $Checks[$Name] = New-Check 'skip' $MissingDetail
    return
  }
  $Checks[$Name] = New-Check 'blocked' $MissingDetail
}

function Get-LiveGate($State) {
  $checks = [ordered]@{}
  if (-not $State.IsWindows) {
    foreach ($name in @('platform', 'python', 'pillow', 'pywin32', 'tesseract', 'ffmpeg', 'ffprobe', 'client', 'capture')) {
      $checks[$name] = New-Check 'skip' 'Không áp dụng ngoài Windows'
    }
    return [pscustomobject]@{ Gate = 'skip'; Checks = $checks }
  }

  $checks['platform'] = New-Check 'pass' 'Windows'
  Add-Presence $checks 'ffmpeg' $State.Ffmpeg 'Có ffmpeg; capture cửa sổ không dùng' 'Không có ffmpeg; capture cửa sổ không dùng' $true
  Add-Presence $checks 'ffprobe' $State.Ffprobe 'Có ffprobe; capture cửa sổ không dùng' 'Không có ffprobe; capture cửa sổ không dùng' $true
  Add-Presence $checks 'python' $State.Python 'Có Python' 'Không có Python' $false
  Add-Presence $checks 'pillow' $State.Pillow 'Có Pillow' 'Không có Pillow' $false
  Add-Presence $checks 'pywin32' $State.Pywin32 'Có pywin32' 'Không có pywin32' $false
  Add-Presence $checks 'tesseract' $State.Tesseract 'Có Tesseract' 'Không có Tesseract' $false
  if ($State.Client -eq 'visible') {
    $checks['client'] = New-Check 'pass' 'Có cửa sổ TFT đang hiện'
  } elseif ($State.Client -eq 'hidden') {
    $checks['client'] = New-Check 'blocked' 'Không thấy cửa sổ TFT đang hiện'
  } else {
    $checks['client'] = New-Check 'skip' 'Chưa dò cửa sổ'
  }

  $ready = $State.Python -eq 'present' -and $State.Pillow -eq 'present' -and $State.Pywin32 -eq 'present' -and $State.Tesseract -eq 'present' -and $State.Client -eq 'visible'
  if ($ready) {
    $checks['capture'] = New-Check 'skip' 'Chưa lấy mẫu'
    return [pscustomobject]@{ Gate = 'ready'; Checks = $checks }
  }
  $checks['capture'] = New-Check 'skip' 'Chưa chụp vì thiếu điều kiện'
  return [pscustomobject]@{ Gate = 'blocked'; Checks = $checks }
}

function Apply-DetailOverrides($Checks) {
  foreach ($key in @($script:DetailOverride.Keys)) {
    if ($Checks.Contains($key)) {
      $Checks[$key].detail = Protect-Text ([string]$script:DetailOverride[$key])
    }
  }
}

function Use-Gate($Gate) {
  $script:Result.Checks = $Gate.Checks
  Apply-DetailOverrides $script:Result.Checks
  if ($Gate.Gate -eq 'skip') {
    $script:Result.Status = 'skip'
    $script:Result.ExitCode = 4
    $script:Result.LiveClient = 'NOT_RUN'
    return
  }
  if ($Gate.Gate -eq 'ready') {
    $script:Result.Checks['capture'] = New-Check 'skip' 'Classify không chụp khung'
    $script:Result.Status = 'skip'
    $script:Result.ExitCode = 4
    $script:Result.LiveClient = 'NOT_RUN'
    return
  }
  $script:Result.Status = 'blocked'
  $script:Result.ExitCode = 2
  $script:Result.LiveClient = 'NOT_RUN'
}

function Read-StateToken($Obj, [string]$Name, [string[]]$Allowed) {
  $value = Get-JsonField $Obj $Name
  $text = [string]$value
  if ($Allowed -notcontains $text) { throw 'bad-manifest' }
  return $text
}

function Convert-ManifestState($Manifest) {
  $hostIsWindows = Get-JsonField $Manifest 'isWindows'
  if ($hostIsWindows -isnot [bool]) { throw 'bad-manifest' }
  $tools = @('python', 'pillow', 'pywin32', 'tesseract', 'ffmpeg', 'ffprobe')
  $allowed = @('present', 'missing', 'not-probed')
  $state = @{
    IsWindows = [bool]$hostIsWindows
    Client = (Read-StateToken $Manifest 'client' @('visible', 'hidden', 'not-probed'))
  }
  foreach ($name in $tools) {
    $token = Read-StateToken $Manifest $name $allowed
    if ($name -eq 'python') { $state.Python = $token }
    elseif ($name -eq 'pillow') { $state.Pillow = $token }
    elseif ($name -eq 'pywin32') { $state.Pywin32 = $token }
    elseif ($name -eq 'tesseract') { $state.Tesseract = $token }
    elseif ($name -eq 'ffmpeg') { $state.Ffmpeg = $token }
    elseif ($name -eq 'ffprobe') { $state.Ffprobe = $token }
  }
  return $state
}

function Test-ToolOnPath([string]$Name) {
  $cmd = Get-Command $Name -ErrorAction SilentlyContinue
  return [bool]$cmd
}

function Get-SafeVersion([string]$Text) {
  if ([string]::IsNullOrWhiteSpace($Text)) { return $null }
  $line = (($Text -split '\r?\n')[0]).Trim()
  if ($line.Length -gt 80) { $line = $line.Substring(0, 80) }
  if ($line -match '[\\/]' -or $line -match '(?i)(users|home|riot|secret|appdata)') { return 'present' }
  return $line
}

function Find-PythonExe {
  if (-not [string]::IsNullOrWhiteSpace($Python)) {
    if (Test-Path -LiteralPath $Python) { return (Resolve-Path -LiteralPath $Python).Path }
    $cmd = Get-Command $Python -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source) { return [string]$cmd.Source }
    return ''
  }
  foreach ($name in @('python', 'python3')) {
    $cmd = Get-Command $name -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source) { return [string]$cmd.Source }
  }
  return ''
}

function Invoke-PythonCode([string]$Code) {
  return Invoke-Bounded -FilePath $script:PythonExe -ArgumentList @('-c', $Code) -TimeoutSec 5 -WorkingDirectory $script:RepoRoot
}

function Get-ImportState([string]$Code, [string]$OverrideKey, [string]$TimeoutDetail) {
  $ran = Invoke-PythonCode $Code
  if ($ran.TimedOut) {
    $script:DetailOverride[$OverrideKey] = $TimeoutDetail
    return 'missing'
  }
  if ($ran.ExitCode -eq 0) { return 'present' }
  return 'missing'
}

function Get-ReaderPath {
  $path = Join-Path $script:RepoRoot 'scripts'
  return (Join-Path $path 'hud-reader.py')
}

function Invoke-FrameProbe {
  $enc = New-Object System.Text.UTF8Encoding $false
  $probe = Join-Path $script:Work 'probe_frame.py'
  if (-not (Test-Path -LiteralPath $probe)) {
    [IO.File]::WriteAllText($probe, $script:ProbeSource, $enc)
  }
  $limit = [string][int]$BlackLumaMax
  $ran = Invoke-Bounded -FilePath $script:PythonExe -ArgumentList @($probe, (Get-ReaderPath), $Capture, $limit) -TimeoutSec 5 -WorkingDirectory $script:RepoRoot
  if ($ran.TimedOut) {
    return [pscustomobject]@{ Ok = $false; Reason = 'timeout'; Available = $false; Black = $false }
  }
  $line = Get-LastJsonLine $ran.Stdout
  if ($ran.ExitCode -ne 0 -or [string]::IsNullOrWhiteSpace($line)) {
    return [pscustomobject]@{ Ok = $false; Reason = 'probe-failed'; Available = $false; Black = $false }
  }
  try { $obj = $line | ConvertFrom-Json } catch {
    return [pscustomobject]@{ Ok = $false; Reason = 'probe-failed'; Available = $false; Black = $false }
  }
  $available = Get-JsonField $obj 'available'
  if ($available -isnot [bool]) {
    return [pscustomobject]@{ Ok = $false; Reason = 'probe-failed'; Available = $false; Black = $false }
  }
  $err = Get-JsonField $obj 'error'
  if ($null -ne $err -and -not [string]::IsNullOrWhiteSpace([string]$err)) {
    return [pscustomobject]@{ Ok = $true; Reason = 'probe-failed'; Available = $false; Black = $false }
  }
  $black = Get-JsonField $obj 'black'
  $isBlack = $false
  if ($black -is [bool]) { $isBlack = [bool]$black }
  return [pscustomobject]@{ Ok = $true; Reason = ''; Available = [bool]$available; Black = $isBlack }
}

function Get-MachineState {
  $state = @{
    IsWindows = ($env:OS -eq 'Windows_NT')
    Python = 'not-probed'
    Pillow = 'not-probed'
    Pywin32 = 'not-probed'
    Tesseract = 'not-probed'
    Ffmpeg = 'not-probed'
    Ffprobe = 'not-probed'
    Client = 'not-probed'
  }
  if (-not $state.IsWindows) { return $state }

  if (Test-ToolOnPath 'ffmpeg') { $state.Ffmpeg = 'present' } else { $state.Ffmpeg = 'missing' }
  if (Test-ToolOnPath 'ffprobe') { $state.Ffprobe = 'present' } else { $state.Ffprobe = 'missing' }
  if (Test-ToolOnPath $Tesseract) { $state.Tesseract = 'present' } else { $state.Tesseract = 'missing' }

  $script:PythonExe = Find-PythonExe
  if ([string]::IsNullOrWhiteSpace($script:PythonExe)) {
    $state.Python = 'missing'
    return $state
  }
  $hello = Invoke-PythonCode 'import sys; print(sys.version.split()[0])'
  if ($hello.TimedOut) {
    $state.Python = 'missing'
    $script:DetailOverride['python'] = 'Python không trả lời'
    $script:PythonExe = ''
    return $state
  }
  if ($hello.ExitCode -ne 0) {
    $state.Python = 'missing'
    $script:PythonExe = ''
    return $state
  }
  $state.Python = 'present'
  $script:Result.PythonVersion = Get-SafeVersion $hello.Stdout

  $state.Pillow = Get-ImportState 'import PIL' 'pillow' 'Pillow không trả lời'
  $state.Pywin32 = Get-ImportState 'import win32gui, win32ui, pywintypes' 'pywin32' 'pywin32 không trả lời'
  if ($state.Tesseract -eq 'present') {
    $version = Invoke-Bounded -FilePath $Tesseract -ArgumentList @('--version') -TimeoutSec 5
    if (-not $version.TimedOut -and $version.ExitCode -eq 0) {
      $raw = $version.Stdout
      if ([string]::IsNullOrWhiteSpace($raw)) { $raw = $version.Stderr }
      $script:Result.TesseractVersion = Get-SafeVersion $raw
    }
  }
  if ($state.Ffmpeg -eq 'present') {
    $version = Invoke-Bounded -FilePath 'ffmpeg' -ArgumentList @('-version') -TimeoutSec 5
    if (-not $version.TimedOut -and $version.ExitCode -eq 0) {
      $script:Result.FfmpegVersion = Get-SafeVersion $version.Stdout
    }
  }
  if ($state.Python -eq 'present' -and $state.Pillow -eq 'present' -and $state.Pywin32 -eq 'present') {
    $probe = Invoke-FrameProbe
    if (-not $probe.Ok -or $probe.Reason -eq 'timeout') {
      $state.Client = 'hidden'
      if ($probe.Reason -eq 'timeout') {
        $script:DetailOverride['client'] = 'Không dò được cửa sổ trong thời gian chờ'
      } else {
        $script:DetailOverride['client'] = 'Không dò được cửa sổ'
      }
    } elseif (-not $probe.Available) {
      $state.Client = 'hidden'
    } else {
      $state.Client = 'visible'
    }
  }
  return $state
}

function Import-ReaderRecord([string]$Text) {
  $line = Get-LastJsonLine $Text
  if ([string]::IsNullOrWhiteSpace($line)) { return $null }
  try { $obj = $line | ConvertFrom-Json } catch { return $null }
  $capture = Get-OptionalDouble $obj 'captureLatencyMs'
  $recognition = Get-OptionalDouble $obj 'recognitionLatencyMs'
  $endToEnd = Get-OptionalDouble $obj 'endToEndLatencyMs'
  if ($null -eq $capture -or $null -eq $recognition -or $null -eq $endToEnd) { return $null }
  $detected = Get-JsonField $obj 'hudDetected'
  $hud = $false
  if ($detected -is [bool]) { $hud = [bool]$detected }
  return [pscustomobject]@{
    Capture = $capture
    Recognition = $recognition
    EndToEnd = $endToEnd
    HudDetected = $hud
    Unavailable = (Test-UnavailableRecord $obj)
  }
}

function Add-Frame([double]$Capture, [double]$Recognition, [double]$EndToEnd, [bool]$Black, [bool]$Unavailable, [bool]$HudDetected) {
  [void]$script:Result.CaptureMs.Add($Capture)
  [void]$script:Result.RecognitionMs.Add($Recognition)
  [void]$script:Result.EndToEndMs.Add($EndToEnd)
  $script:Result.Samples = $script:Result.CaptureMs.Count
  $script:Result.Frames.total = [int]$script:Result.Frames.total + 1
  if ($Black) { $script:Result.Frames.black = [int]$script:Result.Frames.black + 1 }
  if ($Unavailable) { $script:Result.Frames.unavailable = [int]$script:Result.Frames.unavailable + 1 }
  if ($HudDetected) { $script:Result.Frames.hudDetected = [int]$script:Result.Frames.hudDetected + 1 }
}

function Invoke-LiveSamples {
  $good = 0
  $intervalText = ([double]$Interval).ToString('0.####', [Globalization.CultureInfo]::InvariantCulture)
  for ($index = 0; $index -lt $Samples; $index++) {
    $probe = Invoke-FrameProbe
    if (-not $probe.Ok) {
      $script:Result.TimedOut = ($probe.Reason -eq 'timeout')
      $script:Result.Checks['capture'] = New-Check 'fail' 'Không dò được khung'
      $script:Result.Status = 'fail'
      $script:Result.ExitCode = 3
      $script:Result.LiveClient = 'NOT_RUN'
      return
    }
    $output = Join-Path $script:Work ('sample-' + $index + '.json')
    $ran = Invoke-Bounded -FilePath $script:PythonExe -ArgumentList @(
      (Get-ReaderPath), '--once', '--interval', $intervalText, '--capture', $Capture,
      '--tesseract', $Tesseract, '--output', $output
    ) -TimeoutSec $TimeoutSec -WorkingDirectory $script:RepoRoot
    if ($ran.TimedOut) {
      $script:Result.TimedOut = $true
      $script:Result.Checks['capture'] = New-Check 'fail' 'Hết thời gian chờ'
      $script:Result.Status = 'fail'
      $script:Result.ExitCode = 3
      $script:Result.LiveClient = 'NOT_RUN'
      return
    }
    if ($ran.ExitCode -ne 0) {
      $script:Result.Checks['capture'] = New-Check 'fail' 'hud-reader thoát khác 0'
      $script:Result.Status = 'fail'
      $script:Result.ExitCode = 3
      $script:Result.LiveClient = 'NOT_RUN'
      return
    }
    $record = Import-ReaderRecord $ran.Stdout
    if ($null -eq $record) {
      $script:Result.Checks['capture'] = New-Check 'fail' 'hud-reader thoát khác 0'
      $script:Result.Status = 'fail'
      $script:Result.ExitCode = 3
      $script:Result.LiveClient = 'NOT_RUN'
      return
    }
    $frameBlack = $probe.Available -and $probe.Black
    $frameUnavailable = (-not $probe.Available) -or $record.Unavailable
    Add-Frame $record.Capture $record.Recognition $record.EndToEnd $frameBlack $frameUnavailable $record.HudDetected
    if (-not $frameBlack -and -not $frameUnavailable) { $good++ }
  }
  if ($good -lt 1) {
    $script:Result.Checks['capture'] = New-Check 'fail' 'Không có khung nào dùng được'
    $script:Result.Status = 'fail'
    $script:Result.ExitCode = 3
    $script:Result.LiveClient = 'NOT_RUN'
    return
  }
  $script:Result.Checks['capture'] = New-Check 'pass' 'Đã lấy mẫu qua hud-reader'
  $script:Result.Status = 'pass'
  $script:Result.ExitCode = 0
  $script:Result.LiveClient = 'SAMPLED'
}

function Invoke-Live {
  $state = Get-MachineState
  $gate = Get-LiveGate $state
  $script:Result.Checks = $gate.Checks
  Apply-DetailOverrides $script:Result.Checks
  if ($gate.Gate -eq 'skip') {
    $script:Result.Status = 'skip'
    $script:Result.ExitCode = 4
    $script:Result.LiveClient = 'NOT_RUN'
    return
  }
  if ($gate.Gate -ne 'ready') {
    $script:Result.Status = 'blocked'
    $script:Result.ExitCode = 2
    $script:Result.LiveClient = 'NOT_RUN'
    return
  }
  Invoke-LiveSamples
}

function Invoke-Classify {
  if ([string]::IsNullOrWhiteSpace($ManifestPath) -or -not (Test-Path -LiteralPath $ManifestPath)) {
    $script:Result.Status = 'fail'
    $script:Result.ExitCode = 3
    return
  }
  $manifest = [IO.File]::ReadAllText($ManifestPath) | ConvertFrom-Json
  $state = Convert-ManifestState $manifest
  Use-Gate (Get-LiveGate $state)
}

function Get-DefaultFixturePath {
  $path = $script:RepoRoot
  foreach ($part in @('test', 'harness', 'windows-live', 'fixtures', 'sample-pass.jsonl')) {
    $path = Join-Path $path $part
  }
  return $path
}

function Invoke-Fixture {
  Set-AllChecks 'skip' 'Chế độ fixture không dùng công cụ này'
  $path = $FixturePath
  if ([string]::IsNullOrWhiteSpace($path)) { $path = Get-DefaultFixturePath }
  if (-not (Test-Path -LiteralPath $path)) {
    $script:Result.Status = 'fail'
    $script:Result.ExitCode = 3
    return
  }
  $text = [IO.File]::ReadAllText($path)
  foreach ($line in ($text -split '\r?\n')) {
    if ([string]::IsNullOrWhiteSpace($line)) { continue }
    $capture = 0.0
    $recognition = 0.0
    $endToEnd = 0.0
    $black = $false
    $detected = $false
    $unavailable = $false
    try {
      $obj = $line | ConvertFrom-Json
      $capture = Get-RequiredDouble $obj 'captureLatencyMs'
      $recognition = Get-RequiredDouble $obj 'recognitionLatencyMs'
      $endToEnd = Get-RequiredDouble $obj 'endToEndLatencyMs'
      $black = Get-RequiredBool $obj 'blackFrame'
      $detected = Get-RequiredBool $obj 'hudDetected'
      $unavailable = Test-UnavailableRecord $obj
    } catch {
      Reset-Samples
      $script:Result.Status = 'fail'
      $script:Result.ExitCode = 3
      return
    }
    Add-Frame $capture $recognition $endToEnd $black $unavailable $detected
  }
  if ($script:Result.Samples -eq 0) {
    $script:Result.Status = 'fail'
    $script:Result.ExitCode = 3
    return
  }
  $script:Result.Status = 'pass'
  $script:Result.ExitCode = 0
  $script:Result.LiveClient = 'NOT_RUN'
}

function Invoke-TimeoutProbe {
  Set-AllChecks 'skip' 'Sleeper của harness, không phải client'
  $hostExe = (Get-Process -Id $PID).Path
  $ran = Invoke-Bounded -FilePath $hostExe -ArgumentList @('-NoProfile', '-Command', 'Start-Sleep -Seconds 30') -TimeoutSec $TimeoutSec
  if (-not [string]::IsNullOrWhiteSpace($PidPath)) {
    $enc = New-Object System.Text.UTF8Encoding $false
    [IO.File]::WriteAllText($PidPath, [string]$ran.Process.Id, $enc)
  }
  $script:Result.TimedOut = [bool]$ran.TimedOut
  $gone = $false
  try { $gone = [bool]$ran.Process.HasExited } catch { $gone = $false }
  if (-not $ran.TimedOut -or -not $gone) {
    $script:Result.Status = 'fail'
    $script:Result.ExitCode = 3
    $script:Result.LiveClient = 'NOT_RUN'
    return
  }
  $script:Result.Status = 'pass'
  $script:Result.ExitCode = 0
  $script:Result.LiveClient = 'NOT_RUN'
}

function Invoke-QuoteProbe {
  Set-AllChecks 'skip' 'QuoteProbe của harness, không phải client'
  if ([string]::IsNullOrWhiteSpace($QuotePath)) {
    $script:Result.Status = 'fail'
    $script:Result.ExitCode = 3
    return
  }
  $lines = @(
    (ConvertTo-CommandLineArgument 'plain'),
    (ConvertTo-CommandLineArgument 'a b'),
    (ConvertTo-CommandLineArgument 'Start-Sleep -Seconds 30'),
    (ConvertTo-CommandLineArgument 'a"b'),
    (ConvertTo-CommandLineArgument 'C:\foo\')
  )
  $enc = New-Object System.Text.UTF8Encoding $false
  [IO.File]::WriteAllText($QuotePath, ($lines -join "`n") + "`n", $enc)
  $script:Result.Status = 'pass'
  $script:Result.ExitCode = 0
  $script:Result.LiveClient = 'NOT_RUN'
}

function Test-Bounds {
  if ($TimeoutSec -lt 1 -or $TimeoutSec -gt 120) { return $false }
  if ($Samples -lt 1 -or $Samples -gt 30) { return $false }
  if ($BlackLumaMax -lt 0 -or $BlackLumaMax -gt 255) { return $false }
  if ([double]::IsNaN($Interval) -or [double]::IsInfinity($Interval) -or $Interval -le 0 -or $Interval -gt 5) { return $false }
  return $true
}

function New-WorkDirectory {
  $parent = [IO.Path]::GetTempPath()
  if (-not [string]::IsNullOrWhiteSpace($WorkRoot)) {
    $parent = (Resolve-Path -LiteralPath $WorkRoot).Path
  }
  $dir = Join-Path $parent ('tft-windows-live-' + [guid]::NewGuid().ToString('n'))
  New-Item -ItemType Directory -Path $dir | Out-Null
  $enc = New-Object System.Text.UTF8Encoding $false
  [IO.File]::WriteAllText((Join-Path $dir 'marker.txt'), 'marker', $enc)
  return $dir
}

function Remove-WorkDirectory([string]$Dir) {
  if ([string]::IsNullOrWhiteSpace($Dir)) { return $true }
  try {
    if (Test-Path -LiteralPath $Dir) {
      Remove-Item -LiteralPath $Dir -Recurse -Force -ErrorAction Stop
    }
  } catch {
    return $false
  }
  return -not (Test-Path -LiteralPath $Dir)
}

function Get-NearestRank($Sorted, [double]$Percent) {
  $items = @($Sorted)
  $count = $items.Count
  $rank = [int][Math]::Ceiling($Percent * $count)
  if ($rank -lt 1) { $rank = 1 }
  if ($rank -gt $count) { $rank = $count }
  return [double]$items[$rank - 1]
}

function Get-LatencyStat($Values) {
  $items = @($Values)
  if ($items.Count -eq 1 -and $null -eq $items[0]) { $items = @() }
  # List[double] enumerates as numbers. An empty list becomes an empty array.
  if ($Values -is [System.Collections.ICollection] -and $Values.Count -eq 0) { $items = @() }
  $count = @($items).Count
  if ($count -eq 0) {
    return [pscustomobject]@{ n = 0; min = $null; p50 = $null; p95 = $null; max = $null }
  }
  $sorted = @($items | Sort-Object)
  return [pscustomobject]@{
    n = $count
    min = [double]$sorted[0]
    p50 = (Get-NearestRank $sorted 0.50)
    p95 = (Get-NearestRank $sorted 0.95)
    max = [double]$sorted[$count - 1]
  }
}

function Format-Stat($Stat) {
  return '{"n":' + [string][int]$Stat.n +
    ',"min":' + (Format-NullableNumber $Stat.min) +
    ',"p50":' + (Format-NullableNumber $Stat.p50) +
    ',"p95":' + (Format-NullableNumber $Stat.p95) +
    ',"max":' + (Format-NullableNumber $Stat.max) + '}'
}

function Format-Checks($Checks) {
  $parts = @()
  foreach ($name in @('platform', 'python', 'pillow', 'pywin32', 'tesseract', 'ffmpeg', 'ffprobe', 'client', 'capture')) {
    if ($Checks.Contains($name)) {
      $parts += (Escape-Json $name) + ':' + (Format-Check $Checks[$name])
    }
  }
  return '{' + ($parts -join ',') + '}'
}

function Get-GitValue([string[]]$GitArgs) {
  $git = Get-Command git -ErrorAction SilentlyContinue
  if (-not $git -or -not $git.Source) { return $null }
  $ran = Invoke-Bounded -FilePath $git.Source -ArgumentList (@('-C', $script:RepoRoot) + $GitArgs) -TimeoutSec 10
  if ($ran.TimedOut -or $ran.ExitCode -ne 0) { return $null }
  $line = ''
  foreach ($part in ($ran.Stdout -split '\r?\n')) {
    if (-not [string]::IsNullOrWhiteSpace($part)) { $line = $part.Trim(); break }
  }
  if ($line -notmatch '^[0-9a-fA-F]{40}$') { return $null }
  return $line.ToLowerInvariant()
}

function Get-SummaryJson {
  $capture = Get-LatencyStat $script:Result.CaptureMs
  $recognition = Get-LatencyStat $script:Result.RecognitionMs
  $endToEnd = Get-LatencyStat $script:Result.EndToEndMs
  $git = Get-GitValue @('rev-parse', 'HEAD')
  $blob = Get-GitValue @('hash-object', '--', 'scripts/hud-reader.py')
  $pythonVersion = $script:Result.PythonVersion
  $tesseractVersion = $script:Result.TesseractVersion
  $ffmpegVersion = $script:Result.FfmpegVersion
  $version = '{"git":' + (Escape-Json $git) +
    ',"hudReaderBlob":' + (Escape-Json $blob) +
    ',"powershell":' + (Escape-Json $PSVersionTable.PSVersion.ToString()) +
    ',"python":' + (Escape-Json $pythonVersion) +
    ',"tesseract":' + (Escape-Json $tesseractVersion) +
    ',"ffmpeg":' + (Escape-Json $ffmpegVersion) + '}'
  $frames = '{"total":' + [string][int]$script:Result.Frames.total +
    ',"black":' + [string][int]$script:Result.Frames.black +
    ',"unavailable":' + [string][int]$script:Result.Frames.unavailable +
    ',"hudDetected":' + [string][int]$script:Result.Frames.hudDetected + '}'
  return '{"preflight":"tft-windows-live-v1"' +
    ',"version":' + $version +
    ',"mode":' + (Escape-Json $script:Result.Mode) +
    ',"status":' + (Escape-Json $script:Result.Status) +
    ',"exitCode":' + [string][int]$script:Result.ExitCode +
    ',"liveClient":' + (Escape-Json $script:Result.LiveClient) +
    ',"checks":' + (Format-Checks $script:Result.Checks) +
    ',"samples":' + [string][int]$script:Result.Samples +
    ',"latencyMs":{"capture":' + (Format-Stat $capture) +
      ',"recognition":' + (Format-Stat $recognition) +
      ',"endToEnd":' + (Format-Stat $endToEnd) + '}' +
    ',"frames":' + $frames +
    ',"timeoutSec":' + [string][int]$TimeoutSec +
    ',"timedOut":' + (Format-Bool ([bool]$script:Result.TimedOut)) +
    ',"cleaned":' + (Format-Bool ([bool]$script:Result.Cleaned)) + '}'
}

function Write-PreflightSummary {
  $json = Get-SummaryJson
  Write-Output $json
  if ([string]::IsNullOrWhiteSpace($SummaryPath)) { return $true }
  try {
    $parent = Split-Path -Parent $SummaryPath
    if ($parent -and -not (Test-Path -LiteralPath $parent)) { return $false }
    $enc = New-Object System.Text.UTF8Encoding $false
    [IO.File]::WriteAllText($SummaryPath, $json + "`n", $enc)
    return $true
  } catch {
    return $false
  }
}

function Resolve-RepoRootPath {
  if ([string]::IsNullOrWhiteSpace($RepoRoot)) {
    return (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
  }
  if (-not (Test-Path -LiteralPath $RepoRoot)) { return '' }
  return (Resolve-Path -LiteralPath $RepoRoot).Path
}

$script:Result = New-Result $Mode
$script:RepoRoot = Resolve-RepoRootPath
if ([string]::IsNullOrWhiteSpace($script:RepoRoot)) {
  $script:Result.Cleaned = $true
  [void](Write-PreflightSummary)
  exit 3
}

try {
  if (-not (Test-Bounds)) {
    $script:Result.Status = 'fail'
    $script:Result.ExitCode = 3
    $script:Result.LiveClient = 'NOT_RUN'
  } else {
    $script:Work = New-WorkDirectory
    switch ($Mode) {
      'Fixture' { Invoke-Fixture }
      'Classify' { Invoke-Classify }
      'TimeoutProbe' { Invoke-TimeoutProbe }
      'QuoteProbe' { Invoke-QuoteProbe }
      default { Invoke-Live }
    }
  }
} catch {
  $script:Result.Status = 'fail'
  $script:Result.ExitCode = 3
  $script:Result.LiveClient = 'NOT_RUN'
} finally {
  try { Stop-TrackedProcesses } catch { }
  try { $script:Result.Cleaned = Remove-WorkDirectory $script:Work } catch { $script:Result.Cleaned = $false }
  if (-not $script:Result.Cleaned -and $script:Result.ExitCode -eq 0) {
    $script:Result.Status = 'fail'
    $script:Result.ExitCode = 3
    $script:Result.LiveClient = 'NOT_RUN'
  }
  if (-not [string]::IsNullOrWhiteSpace($SummaryPath)) {
    $summaryParent = Split-Path -Parent $SummaryPath
    if ($summaryParent -and -not (Test-Path -LiteralPath $summaryParent)) {
      $script:Result.Status = 'fail'
      $script:Result.ExitCode = 3
      $script:Result.LiveClient = 'NOT_RUN'
    }
  }
  $wrote = $true
  try { $wrote = Write-PreflightSummary } catch { $wrote = $false }
  if (-not $wrote -and $script:Result.ExitCode -eq 0) {
    $script:Result.ExitCode = 3
    $script:Result.Status = 'fail'
    $script:Result.LiveClient = 'NOT_RUN'
  }
}

exit $script:Result.ExitCode
