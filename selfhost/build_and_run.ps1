# build_and_run.ps1 — собрать self-hosted компилятор, прогнать демо и калькулятор
# Требования: Python 3.9+, gcc в PATH.
# Запуск из корня проекта: powershell -File selfhost\build_and_run.ps1

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$work = Join-Path $env:TEMP ("qnq_selfhost_" + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force $work | Out-Null

Write-Host '[1/7] Сборка qnqc.exe из selfhost/qnqc.qnq ...'
& python (Join-Path $root 'qnq_compiler.py') (Join-Path $root 'selfhost\qnqc.qnq') -o (Join-Path $work 'qnqc.c') --compile -q
if ($LASTEXITCODE -ne 0) { throw 'Не удалось собрать qnqc.exe' }

Write-Host '[2/7] qnqc.exe компилирует демо selfhost/input.qnq ...'
Copy-Item (Join-Path $root 'selfhost\input.qnq') (Join-Path $work 'input.qnq') -Force
Push-Location $work
try {
    & (Join-Path $work 'qnqc.exe')
    if ($LASTEXITCODE -ne 0) { throw 'qnqc завершился с ошибкой на демо' }
} finally {
    Pop-Location
}

Write-Host '[3/7] gcc собирает demo.exe ...'
& gcc (Join-Path $work 'output.c') -o (Join-Path $work 'demo.exe') -std=c11 -Wall -Wextra
if ($LASTEXITCODE -ne 0) { throw 'gcc не собрал output.c (демо)' }

Write-Host '[4/7] Запуск демо:'
& (Join-Path $work 'demo.exe')
if ($LASTEXITCODE -ne 0) { throw 'демо-программа завершилась с ошибкой' }

Write-Host '[5/7] qnqc.exe компилирует калькулятор selfhost/calculator.qnq ...'
Copy-Item (Join-Path $root 'selfhost\calculator.qnq') (Join-Path $work 'input.qnq') -Force
Push-Location $work
try {
    & (Join-Path $work 'qnqc.exe')
    if ($LASTEXITCODE -ne 0) { throw 'qnqc завершился с ошибкой на калькуляторе' }
} finally {
    Pop-Location
}

Write-Host '[6/7] gcc собирает calculator.exe ...'
& gcc (Join-Path $work 'output.c') -o (Join-Path $work 'calculator.exe') -std=c11 -Wall -Wextra
if ($LASTEXITCODE -ne 0) { throw 'gcc не собрал output.c (калькулятор)' }

Write-Host '[7/7] Запуск калькулятора: 7 * 3'
@('7', '3', '3') | & (Join-Path $work 'calculator.exe')
if ($LASTEXITCODE -ne 0) { throw 'калькулятор завершился с ошибкой' }

Write-Host "Готово. Артефакты: $work"
