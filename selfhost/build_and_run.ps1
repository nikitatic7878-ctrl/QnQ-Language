# build_and_run.ps1 — собрать self-hosted компилятор и прогнать демо
# Требования: Python 3.9+, gcc в PATH.
# Запуск из корня проекта: powershell -File selfhost\build_and_run.ps1

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$work = Join-Path $env:TEMP ("qnq_selfhost_" + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force $work | Out-Null

Write-Host '[1/4] Сборка qnqc.exe из selfhost/qnqc.qnq ...'
& python (Join-Path $root 'qnq_compiler.py') (Join-Path $root 'selfhost\qnqc.qnq') -o (Join-Path $work 'qnqc.c') --compile -q
if ($LASTEXITCODE -ne 0) { throw 'Не удалось собрать qnqc.exe' }

Write-Host '[2/4] Запуск qnqc.exe на selfhost/input.qnq ...'
Copy-Item (Join-Path $root 'selfhost\input.qnq') (Join-Path $work 'input.qnq') -Force
Push-Location $work
try {
    & (Join-Path $work 'qnqc.exe')
    if ($LASTEXITCODE -ne 0) { throw 'qnqc завершился с ошибкой' }
} finally {
    Pop-Location
}

Write-Host '[3/4] Сборка сгенерированного output.c через gcc ...'
& gcc (Join-Path $work 'output.c') -o (Join-Path $work 'demo.exe') -std=c11 -Wall -Wextra
if ($LASTEXITCODE -ne 0) { throw 'gcc не собрал output.c' }

Write-Host '[4/4] Запуск результата:'
& (Join-Path $work 'demo.exe')
if ($LASTEXITCODE -ne 0) { throw 'демо-программа завершилась с ошибкой' }

Write-Host "Готово. Артефакты: $work"
