param(
    [string]$Prompt,
    [string]$Model
)

$ErrorActionPreference = 'Stop'
$env:PYTHONIOENCODING = 'utf-8'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    $python = Join-Path (Split-Path -Parent $PSScriptRoot) 'deepagents-demo\.venv\Scripts\python.exe'
}
if (-not (Test-Path -LiteralPath $python)) {
    throw 'Python environment missing. Create .venv and install requirements.txt first.'
}

$sdkSource = Join-Path $PSScriptRoot 'deepagents\libs\deepagents'
$env:PYTHONPATH = "$(Join-Path $PSScriptRoot 'src');$sdkSource"
if ($Model) {
    $env:OPENAI_MODEL = $Model
}

$runner = Join-Path $PSScriptRoot 'harness.py'
if ($Prompt) {
    & $python $runner --prompt $Prompt
} else {
    & $python $runner
}
exit $LASTEXITCODE
