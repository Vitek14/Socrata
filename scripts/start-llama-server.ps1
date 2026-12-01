<#
.SYNOPSIS
  Start a local llama.cpp server with the OpenAI-compatible API for Socrata.

.DESCRIPTION
  Wraps the llama-server binary in a llama.cpp build.  The server exposes the
  OpenAI-compatible endpoints Socrata expects at http://127.0.0.1:8080/v1.

.EXAMPLE
  .\scripts\start-llama-server.ps1 -Model "G:\models\qwen2.5-7b-instruct-q4_k_m.gguf"

.EXAMPLE
  .\scripts\start-llama-server.ps1 -Model "G:\models\mistral-7b.gguf" -Port 8080 -CtxSize 8192
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Model,

    [int]$Port = 8080,
    [int]$CtxSize = 16384,
    [int]$GpuLayers = 0,
    [string]$ServerDir = "G:\NEURO\llama-cpp"
)

$ErrorActionPreference = "Stop"

$serverExe = Join-Path $ServerDir "llama-server.exe"
if (-not (Test-Path $serverExe)) {
    throw "llama-server.exe not found in '$ServerDir'. Pass -ServerDir <path-to-llama.cpp-build>."
}
if (-not (Test-Path $Model)) {
    throw "Model file not found: $Model"
}

Write-Host "Starting llama-server" -ForegroundColor Cyan
Write-Host "  model : $Model"
Write-Host "  api   : http://127.0.0.1:$Port/v1"
Write-Host "  ctx   : $CtxSize"
Write-Host ""

$arguments = @(
    "-m", $Model,
    "--host", "127.0.0.1",
    "--port", "$Port",
    "-c", "$CtxSize",
    "-ngl", "$GpuLayers"
)

& $serverExe @arguments
