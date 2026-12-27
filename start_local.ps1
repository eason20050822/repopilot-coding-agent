<#
.SYNOPSIS
    Start RepoPilot on 127.0.0.1 (FastAPI 8765 and Vite 5173). Stop with Ctrl+C.
.DESCRIPTION
    Use PowerShell 5.1 or 7, Python 3.10+, Node 22.12+ and npm.
    First run creates .venv and installs requirements and frontend dependencies.
    Existing versions that match the project are reused without registry access.
.PARAMETER CheckOnly
    Check installed dependencies and ports. Do not install or start anything.
.PARAMETER InstallOnly
    Prepare dependencies without starting the services.
.PARAMETER SmokeTest
    Start both services, check HTTP responses, then clean up and return.
.PARAMETER Offline
    Never install anything. Fail if a required dependency is unavailable.
.EXAMPLE
    .\start_local.ps1 -SmokeTest -Offline
#>
[CmdletBinding(DefaultParameterSetName = 'Run')]
param(
    [Parameter(ParameterSetName = 'Check')][switch]$CheckOnly,
    [Parameter(ParameterSetName = 'Install')][switch]$InstallOnly,
    [Parameter(ParameterSetName = 'Smoke')][switch]$SmokeTest,
    [switch]$Offline
)

$ErrorActionPreference = 'Stop'
$launcher = Join-Path $PSScriptRoot 'scripts/start_local.py'
$options = @()
if ($CheckOnly) { $options += '--check-only' }
if ($InstallOnly) { $options += '--install-only' }
if ($SmokeTest) { $options += '--smoke-test' }
if ($Offline) { $options += '--offline' }

# Prefer the existing venv even when the base interpreter is absent from PATH.
$python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
$prefix = @()
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    $python = Join-Path $PSScriptRoot '.venv/bin/python'
}
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    $python = $null
    foreach ($name in @('py.exe', 'python', 'python3')) {
        $command = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if (-not $command) { continue }
        $prefix = @()
        if ($name -eq 'py.exe') { $prefix = @('-3') }
        & $command.Source @prefix -c 'import sys; sys.exit(int(sys.version_info < (3, 10)))'
        if ($LASTEXITCODE -eq 0) {
            $python = $command.Source
            break
        }
    }
}
if (-not $python) { throw 'Install Python 3.10+ and add it to PATH.' }
& $python @prefix -X utf8 $launcher @options
exit $LASTEXITCODE
