#requires -Version 5.1
# Harness cho scripts/windows-live-preflight.ps1. Khong mo client va khong cai cong cu.
[CmdletBinding()]
param()

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if (Get-Variable -Name PSNativeCommandUseErrorActionPreference -ErrorAction SilentlyContinue) {
  $PSNativeCommandUseErrorActionPreference = $false
}

$script:Repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..\..')).Path
$script:Product = Join-Path $script:Repo 'scripts\windows-live-preflight.ps1'
$script:HostExe = (Get-Process -Id $PID).Path
$script:TempRoot = Join-Path ([IO.Path]::GetTempPath()) ('tft-preflight-tests-' + [guid]::NewGuid().ToString('n'))
New-Item -ItemType Directory -Path $script:TempRoot | Out-Null
$script:Failures = New-Object System.Collections.Generic.List[string]
$script:Secret = 'DoNotLogSecretName'

function ConvertTo-WinArg([string]$Value) {
  if ($null -eq $Value) { $Value = '' }
  if ($Value.Length -eq 0) { return '""' }
  $needsQuote = $Value -match '[\s"]' -or $Value.EndsWith('\')
  if (-not $needsQuote) { return $Value }
  $escaped = $Value -replace '(\\*)"', '$1$1\"'
  $escaped = $escaped -replace '(\\+)$', '$1$1'
  return '"' + $escaped + '"'
}

function Invoke-Harness {
  param(
    [Parameter(Mandatory = $true)][string]$File,
    [string[]]$UserArgs
  )
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName = $script:HostExe
  $psi.UseShellExecute = $false
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $psi.CreateNoWindow = $true
  $psi.WorkingDirectory = $script:Repo
  $all = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $File) + @($UserArgs)
  if ($null -ne $psi.PSObject.Properties['ArgumentList']) {
    foreach ($arg in $all) { [void]$psi.ArgumentList.Add($arg) }
  } else {
    $quoted = @()
    foreach ($arg in $all) { $quoted += (ConvertTo-WinArg $arg) }
    $psi.Arguments = $quoted -join ' '
  }
  $proc = New-Object System.Diagnostics.Process
  $proc.StartInfo = $psi
  [void]$proc.Start()
  $outTask = $proc.StandardOutput.ReadToEndAsync()
  $errTask = $proc.StandardError.ReadToEndAsync()
  [void]$proc.WaitForExit()
  $stdout = ''
  $stderr = ''
  if ($outTask.Wait(5000)) { $stdout = [string]$outTask.Result }
  if ($errTask.Wait(5000)) { $stderr = [string]$errTask.Result }
  return [pscustomobject]@{ Code = $proc.ExitCode; Stdout = $stdout; Stderr = $stderr }
}

function Read-Summary([string]$Path) {
  $text = Get-Content -LiteralPath $Path -Raw -Encoding UTF8
  return ($text | ConvertFrom-Json)
}

function Assert-NoLeak([string]$Name, [string]$Text) {
  if ($Text -match [regex]::Escape($script:Secret)) { throw "$Name leaked the fixture note" }
  foreach ($varName in @('USERNAME', 'USER')) {
    $value = [Environment]::GetEnvironmentVariable($varName)
    if (-not [string]::IsNullOrWhiteSpace($value) -and $value.Length -gt 2 -and $Text -match [regex]::Escape($value)) {
      throw "$Name leaked the account name"
    }
  }
  if ($Text -match 'iVBOR|data:image|privateNote|TFT client frame unavailable') {
    throw "$Name leaked a frame or reader detail"
  }
}

function New-CaseDir([string]$Name) {
  $safe = $Name -replace '[^A-Za-z0-9._ -]', '-'
  $dir = Join-Path $script:TempRoot $safe
  New-Item -ItemType Directory -Path $dir -Force | Out-Null
  return $dir
}

function Assert-Run {
  param(
    [Parameter(Mandatory = $true)][string]$Name,
    [string]$File = $script:Product,
    [string[]]$UserArgs
  )
  $case = New-CaseDir $Name
  $summary = Join-Path $case 'summary.json'
  $work = Join-Path $case 'work'
  New-Item -ItemType Directory -Path $work | Out-Null
  $args = @($UserArgs) + @('-SummaryPath', $summary, '-RepoRoot', $script:Repo, '-WorkRoot', $work)
  $ran = Invoke-Harness -File $File -UserArgs $args
  if (-not (Test-Path -LiteralPath $summary)) { throw "$Name did not write a summary" }
  $raw = Get-Content -LiteralPath $summary -Raw -Encoding UTF8
  Assert-NoLeak $Name ($raw + "`n" + $ran.Stdout + "`n" + $ran.Stderr)
  $json = $raw | ConvertFrom-Json
  if ([int]$ran.Code -ne [int]$json.exitCode) {
    throw "$Name process exit $($ran.Code) but summary exit $($json.exitCode)"
  }
  if (-not $json.cleaned) { throw "$Name reported cleaned=false" }
  $left = @(Get-ChildItem -LiteralPath $work -Force -ErrorAction SilentlyContinue)
  if ($left.Count -ne 0) { throw "$Name left $($left.Count) entries in the work root" }
  return [pscustomobject]@{ Run = $ran; Json = $json; Raw = $raw; Case = $case }
}

function Assert-Keys($Name, $Obj, [string[]]$Allowed) {
  $names = @($Obj.PSObject.Properties.Name)
  foreach ($name in $names) {
    if ($Allowed -notcontains $name) { throw "$Name has extra key $name" }
  }
  foreach ($name in $Allowed) {
    if ($names -notcontains $name) { throw "$Name missing key $name" }
  }
}

function Assert-Schema([string]$Name, $Json) {
  Assert-Keys $Name $Json @(
    'preflight', 'version', 'mode', 'status', 'exitCode', 'liveClient', 'checks',
    'samples', 'latencyMs', 'frames', 'timeoutSec', 'timedOut', 'cleaned'
  )
  Assert-Keys "$Name version" $Json.version @('git', 'hudReaderBlob', 'powershell', 'python', 'tesseract', 'ffmpeg')
  Assert-Keys "$Name latency" $Json.latencyMs @('capture', 'recognition', 'endToEnd')
  foreach ($metric in @('capture', 'recognition', 'endToEnd')) {
    Assert-Keys "$Name $metric" $Json.latencyMs.$metric @('n', 'min', 'p50', 'p95', 'max')
  }
  Assert-Keys "$Name frames" $Json.frames @('total', 'black', 'unavailable', 'hudDetected')
  if ($Json.preflight -ne 'tft-windows-live-v1') { throw "$Name preflight id" }
}

function Assert-Stat([string]$Name, $Stat, [double]$N, [double]$Min, [double]$P50, [double]$P95, [double]$Max) {
  if ([int]$Stat.n -ne [int]$N) { throw "$Name n $($Stat.n)" }
  foreach ($pair in @(
      @('min', $Stat.min, $Min),
      @('p50', $Stat.p50, $P50),
      @('p95', $Stat.p95, $P95),
      @('max', $Stat.max, $Max)
    )) {
    $delta = [Math]::Abs([double]$pair[1] - [double]$pair[2])
    if ($delta -gt 0.001) { throw "$Name $($pair[0]) expected $($pair[2]) got $($pair[1])" }
  }
}

function Assert-CheckStatus([string]$Name, $Json, $Expect) {
  foreach ($prop in @($Expect.PSObject.Properties)) {
    $actual = [string]$Json.checks.($prop.Name).status
    if ($actual -ne [string]$prop.Value) {
      throw "$Name check $($prop.Name) expected $($prop.Value) got $actual"
    }
  }
}

function Invoke-Case([string]$Name, [scriptblock]$Body) {
  try {
    & $Body
    Write-Output "PASS $Name"
  } catch {
    $message = $_.Exception.Message
    $script:Failures.Add("$Name :: $message")
    Write-Output "FAIL $Name :: $message"
  }
}

$captures = Join-Path $script:Repo 'captures'
$capturesExisted = Test-Path -LiteralPath $captures

try {
  Invoke-Case 'quote' {
    $case = New-CaseDir 'quote'
    $quote = Join-Path $case 'quotes.txt'
    $ran = Assert-Run -Name 'quote-run' -UserArgs @('-Mode', 'QuoteProbe', '-QuotePath', $quote)
    if ($ran.Run.Code -ne 0) { throw "exit $($ran.Run.Code)" }
    $lines = @(Get-Content -LiteralPath $quote -Encoding UTF8)
    $expected = @(
      'plain',
      '"a b"',
      '"Start-Sleep -Seconds 30"',
      '"a\"b"',
      '"C:\foo\\"'
    )
    if ($lines.Count -ne $expected.Count) { throw "quote lines $($lines.Count)" }
    for ($i = 0; $i -lt $expected.Count; $i++) {
      if ($lines[$i] -ne $expected[$i]) { throw "quote[$i] expected $($expected[$i]) got $($lines[$i])" }
    }
  }

  $classify = Join-Path $PSScriptRoot 'fixtures\classify'
  foreach ($file in @(Get-ChildItem -LiteralPath $classify -Filter '*.json')) {
    if ($file.Name -eq 'invalid.json') { continue }
    $manifest = Get-Content -LiteralPath $file.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
    $caseName = [IO.Path]::GetFileNameWithoutExtension($file.Name)
    Invoke-Case $caseName {
      $ran = Assert-Run -Name $caseName -UserArgs @('-Mode', 'Classify', '-ManifestPath', $file.FullName)
      Assert-Schema $caseName $ran.Json
      if ($ran.Json.mode -ne 'Classify') { throw 'mode' }
      if ($ran.Json.liveClient -ne 'NOT_RUN') { throw 'liveClient' }
      if ([string]$ran.Json.status -ne [string]$manifest.expect.status) {
        throw "status $($ran.Json.status)"
      }
      if ([int]$ran.Json.exitCode -ne [int]$manifest.expect.exitCode) {
        throw "exit $($ran.Json.exitCode)"
      }
      Assert-CheckStatus $caseName $ran.Json $manifest.expect.checks
      if ($null -ne $ran.Json.version.python) { throw 'classify probed python' }
    }.GetNewClosure()
  }

  Invoke-Case 'invalid-manifest' {
    $path = Join-Path $classify 'invalid.json'
    $ran = Assert-Run -Name 'invalid-manifest' -UserArgs @('-Mode', 'Classify', '-ManifestPath', $path)
    if ([int]$ran.Json.exitCode -ne 3 -or $ran.Json.status -ne 'fail') { throw "exit $($ran.Json.exitCode) $($ran.Json.status)" }
    if ($ran.Json.liveClient -ne 'NOT_RUN') { throw 'liveClient' }
  }

  Invoke-Case 'fixture-pass' {
    $path = Join-Path $PSScriptRoot 'fixtures\sample-pass.jsonl'
    $ran = Assert-Run -Name 'fixture-pass' -UserArgs @('-Mode', 'Fixture', '-FixturePath', $path)
    Assert-Schema 'fixture-pass' $ran.Json
    if ($ran.Json.mode -ne 'Fixture' -or $ran.Json.status -ne 'pass' -or [int]$ran.Json.exitCode -ne 0) {
      throw "result $($ran.Json.status) $($ran.Json.exitCode)"
    }
    if ($ran.Json.liveClient -ne 'NOT_RUN') { throw 'liveClient' }
    if ([int]$ran.Json.samples -ne 2) { throw 'samples' }
    if ([int]$ran.Json.frames.total -ne 2 -or [int]$ran.Json.frames.black -ne 1) { throw 'frames black' }
    if ([int]$ran.Json.frames.unavailable -ne 0 -or [int]$ran.Json.frames.hudDetected -ne 1) { throw 'frames signal' }
    Assert-Stat 'capture' $ran.Json.latencyMs.capture 2 10 10 30 30
    Assert-Stat 'recognition' $ran.Json.latencyMs.recognition 2 20 20 50 50
    Assert-Stat 'endToEnd' $ran.Json.latencyMs.endToEnd 2 40 40 90 90
    Assert-CheckStatus 'fixture-pass' $ran.Json ([pscustomobject]@{
        platform = 'skip'; python = 'skip'; pillow = 'skip'; pywin32 = 'skip'
        tesseract = 'skip'; ffmpeg = 'skip'; ffprobe = 'skip'; client = 'skip'; capture = 'skip'
      })
    $head = (& git -C $script:Repo rev-parse HEAD).Trim().ToLowerInvariant()
    $blob = (& git -C $script:Repo hash-object -- scripts/hud-reader.py).Trim().ToLowerInvariant()
    if ($ran.Json.version.git -ne $head) { throw "git $($ran.Json.version.git)" }
    if ($ran.Json.version.hudReaderBlob -ne $blob) { throw "blob $($ran.Json.version.hudReaderBlob)" }
    if ($ran.Json.version.powershell -ne $PSVersionTable.PSVersion.ToString()) { throw 'powershell version' }
    if ($null -ne $ran.Json.version.python) { throw 'fixture python version' }
  }

  Invoke-Case 'fixture-unavailable' {
    $path = Join-Path $PSScriptRoot 'fixtures\sample-unavailable.jsonl'
    $ran = Assert-Run -Name 'fixture-unavailable' -UserArgs @('-Mode', 'Fixture', '-FixturePath', $path)
    if ($ran.Json.status -ne 'pass' -or $ran.Json.liveClient -ne 'NOT_RUN') { throw 'status' }
    if ([int]$ran.Json.frames.total -ne 1 -or [int]$ran.Json.frames.unavailable -ne 1) { throw 'unavailable' }
    if ([int]$ran.Json.frames.black -ne 0 -or [int]$ran.Json.frames.hudDetected -ne 0) { throw 'counts' }
    Assert-Stat 'capture' $ran.Json.latencyMs.capture 1 5 5 5 5
  }

  Invoke-Case 'fixture-bad' {
    $path = Join-Path $PSScriptRoot 'fixtures\sample-bad.jsonl'
    $ran = Assert-Run -Name 'fixture-bad' -UserArgs @('-Mode', 'Fixture', '-FixturePath', $path)
    if ([int]$ran.Json.exitCode -ne 3 -or $ran.Json.status -ne 'fail') { throw 'exit' }
    if ([int]$ran.Json.samples -ne 0 -or [int]$ran.Json.frames.total -ne 0) { throw 'samples kept' }
  }

  Invoke-Case 'fixture-empty' {
    $path = Join-Path $PSScriptRoot 'fixtures\sample-empty.jsonl'
    $ran = Assert-Run -Name 'fixture-empty' -UserArgs @('-Mode', 'Fixture', '-FixturePath', $path)
    if ([int]$ran.Json.exitCode -ne 3 -or [int]$ran.Json.samples -ne 0) { throw 'exit' }
  }

  Invoke-Case 'fixture-default' {
    $ran = Assert-Run -Name 'fixture-default' -UserArgs @('-Mode', 'Fixture')
    if ($ran.Json.status -ne 'pass' -or [int]$ran.Json.samples -ne 2) { throw 'default fixture' }
    if ($ran.Json.liveClient -ne 'NOT_RUN') { throw 'liveClient' }
  }

  Invoke-Case 'spaces' {
    $case = New-CaseDir 'path with spaces'
    $scriptDir = Join-Path $case 'script dir'
    $dataDir = Join-Path $case 'data dir'
    New-Item -ItemType Directory -Path $scriptDir | Out-Null
    New-Item -ItemType Directory -Path $dataDir | Out-Null
    $copied = Join-Path $scriptDir 'windows-live-preflight.ps1'
    Copy-Item -LiteralPath $script:Product -Destination $copied
    $fixture = Join-Path $dataDir 'sample pass.jsonl'
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'fixtures\sample-pass.jsonl') -Destination $fixture
    $ran = Assert-Run -Name 'spaces' -File $copied -UserArgs @('-Mode', 'Fixture', '-FixturePath', $fixture)
    if ($ran.Json.status -ne 'pass' -or [int]$ran.Json.samples -ne 2) { throw 'spaced path failed' }
    if ($ran.Run.Stderr -match [regex]::Escape($script:Secret)) { throw 'stderr leak' }
  }

  Invoke-Case 'timeout' {
    $case = New-CaseDir 'timeout'
    $pidFile = Join-Path $case 'sleeper.txt'
    $watch = [Diagnostics.Stopwatch]::StartNew()
    $ran = Assert-Run -Name 'timeout' -UserArgs @('-Mode', 'TimeoutProbe', '-TimeoutSec', '2', '-PidPath', $pidFile)
    $watch.Stop()
    if ($watch.Elapsed.TotalSeconds -gt 20) { throw "elapsed $($watch.Elapsed.TotalSeconds)" }
    if ($ran.Json.status -ne 'pass' -or $ran.Json.timedOut -ne $true -or $ran.Json.liveClient -ne 'NOT_RUN') {
      throw "probe $($ran.Json.status) timedOut=$($ran.Json.timedOut)"
    }
    if (-not (Test-Path -LiteralPath $pidFile)) { throw 'missing pid' }
    $sleeper = [int](Get-Content -LiteralPath $pidFile -Raw)
    $alive = Get-Process -Id $sleeper -ErrorAction SilentlyContinue
    if ($alive) { throw "sleeper $sleeper still running" }
  }

  Invoke-Case 'reject-timeout' {
    $ran = Assert-Run -Name 'reject-timeout' -UserArgs @('-Mode', 'Fixture', '-TimeoutSec', '0')
    if ([int]$ran.Json.exitCode -ne 3 -or $ran.Json.status -ne 'fail') { throw 'bounds' }
    if ($ran.Json.liveClient -ne 'NOT_RUN') { throw 'liveClient' }
  }

  Invoke-Case 'reader-untouched' {
    & git -C $script:Repo diff --exit-code -- scripts/hud-reader.py scripts/hud_ocr.py scripts/hud_tesseract.py
    if ($LASTEXITCODE -ne 0) { throw 'hud reader files differ from HEAD' }
  }

  Invoke-Case 'workflow-scope' {
    $wf = Join-Path $script:Repo '.github\workflows\windows-live-preflight.yml'
    if (-not (Test-Path -LiteralPath $wf)) { throw 'missing workflow' }
    $text = [IO.File]::ReadAllText($wf)
    foreach ($need in @('windows-latest', 'contents: read', 'windows-live-preflight.ps1', 'run-tests.ps1', '$global:LASTEXITCODE = 0')) {
      if ($text -notmatch [regex]::Escape($need)) { throw "workflow missing $need" }
    }
    foreach ($ban in @('baseline.yml', 'npm ci', 'TFT_SET18', 'secrets.', 'continue-on-error')) {
      if ($text -match [regex]::Escape($ban)) { throw "workflow contains $ban" }
    }
    # Media dependencies belong only to the opt-in synthetic job.
    $preflight = ($text -split '(?m)^  buy-bundle:\s*$', 2)[0]
    if ($preflight -match [regex]::Escape('pip install')) { throw 'preflight installs Python packages' }
    $cleanupAt = $text.LastIndexOf('Remove-Item -LiteralPath $summary -Force')
    $clearAt = $text.LastIndexOf('$global:LASTEXITCODE = 0')
    if ($cleanupAt -lt 0 -or $clearAt -lt $cleanupAt) { throw 'LASTEXITCODE is cleared before cleanup' }
  }
} finally {
  if (-not $capturesExisted -and (Test-Path -LiteralPath $captures)) {
    $script:Failures.Add('captures directory was created')
    Write-Output 'FAIL captures directory was created'
  }
  if (Test-Path -LiteralPath $script:TempRoot) {
    Remove-Item -LiteralPath $script:TempRoot -Recurse -Force -ErrorAction SilentlyContinue
  }
}

if ($script:Failures.Count -gt 0) {
  Write-Output ("FAILED {0}" -f $script:Failures.Count)
  exit 1
}
Write-Output 'OK'
exit 0
