# Runs a built Windows app's self-test and fails the build if it doesn't pass.
#
# PowerShell doesn't wait for a program without a console, and such a program has nowhere to print.
# Started with & the check was over before it had begun, and passed whatever happened.
param([Parameter(Mandatory)][string]$Exe)
$ErrorActionPreference = "Stop"
$out = Join-Path (Get-Location) "selftest.txt"
Remove-Item $out -ErrorAction SilentlyContinue
$p = Start-Process -FilePath (Resolve-Path $Exe) -ArgumentList "--selftest", "`"$out`"" -PassThru
$null = $p.Handle                       # without this the exit code is lost
$ended = $p.WaitForExit(240000)
if (Test-Path $out) { Get-Content $out -Encoding utf8 } else { Write-Host "no output" }
if (-not $ended) { $p.Kill(); throw "the self-test never finished" }
if ($p.ExitCode -ne 0) { throw "the self-test failed ($($p.ExitCode))" }
if (-not (Select-String -Path $out -Pattern "self-test passed" -Quiet)) { throw "the self-test didn't say that it passed" }
