# Run the automated test suite and write a JUnit report.
#   .\scripts\run_tests.ps1              all tests (includes 2 slow tests that run real experiment builds, ~2-6 min extra)
#   .\scripts\run_tests.ps1 -Fast        skip the tests marked "slow"
#   .\scripts\run_tests.ps1 -K "phase4"  only tests whose name matches
param([string]$K = "", [switch]$Fast)
$ErrorActionPreference = "Stop"
$py = if (Test-Path .\.venv\Scripts\python.exe) { ".\.venv\Scripts\python.exe" } else { "python" }
$a = @("-m", "pytest", "-q", "--junitxml", "outputs\test_results_windows.xml")
if ($K) { $a += @("-k", $K) }
if ($Fast) { $a += @("-m", "not slow") }
& $py @a
exit $LASTEXITCODE
