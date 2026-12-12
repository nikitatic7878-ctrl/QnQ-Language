# QnQ 2.2 - регрессионный раннер (PowerShell 5+, без внешних зависимостей)
#
# Запуск из любой папки:
#   powershell -NoProfile -ExecutionPolicy Bypass -File tests\run_tests.ps1
#
# Устройство: каждый тест <имя>.qnq снабжён одним из файлов ожиданий:
#   <имя>.expected        - ожидаемый stdout (сравнение построчно, \r\n нормализуется,
#                           trailing-пробелы в конце строк игнорируются);
#   <имя>.expect_error    - компиляция ОБЯЗАНА упасть (exit 1), а в stderr должны быть
#                           все непустые строки этого файла (подстроки, AND);
#   <имя>.expect_run_error- программа обязана упасть (exit != 0), в stderr - все подстроки;
#   <имя>.expect_warn     - в stderr компилятора ИЛИ программы должны быть эти подстроки;
#   <имя>.expect_exit     - ожидаемый код возврата программы (для .expected-тестов);
#   <имя>.stdin           - stdin программы (иначе пустой ввод);
#   <имя>.args            - аргументы программы, по одному на строку.
# Артефакты (.c/.exe/логи) складываются в tests\_artifacts (игнорируется).

$ErrorActionPreference = 'Continue'

$testsDir = $PSScriptRoot
$root = Split-Path -Parent $testsDir
$compiler = Join-Path $root 'qnq_compiler.py'
$artifactsRoot = Join-Path $testsDir '_artifacts'
# отдельный подкаталог на каждый прогон: параллельные запуски раннера не конфликтуют
# (компиляция идёт с -o в этот каталог, tests/ на запись не используется)
$runId = 'run_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '_' + $PID
$artifacts = Join-Path $artifactsRoot $runId
$python = 'python'

New-Item -ItemType Directory -Force -Path $artifacts | Out-Null
# рабочий каталог для запуска программ: файловые тесты пишут/читают здесь,
# а не в tests/ или корне проекта
$workDir = Join-Path $artifacts 'work'
New-Item -ItemType Directory -Force -Path $workDir | Out-Null

$emptyIn = Join-Path $artifacts 'empty.stdin'
[System.IO.File]::WriteAllBytes($emptyIn, [byte[]]@())

function Read-Text([string]$path) {
    if (-not (Test-Path -LiteralPath $path)) { return '' }
    try {
        return [System.IO.File]::ReadAllText($path, [System.Text.Encoding]::UTF8)
    } catch {
        return ''
    }
}

function Get-NormLines([string]$text) {
    if ($null -eq $text) { $text = '' }
    $text = $text -replace "`r`n", "`n"
    $text = $text -replace "`r", "`n"
    if ($text.Length -eq 0) { return }
    if ($text.EndsWith("`n")) { $text = $text.Substring(0, $text.Length - 1) }
    $parts = $text.Split([char]10)
    $result = New-Object System.Collections.ArrayList
    foreach ($p in $parts) { [void]$result.Add(($p -replace '[ \t]+$', '')) }
    return $result.ToArray()
}

function Get-MissingSubstrings([string]$path, [string]$text) {
    $missing = @()
    if (-not (Test-Path -LiteralPath $path)) { return @() }
    $content = Read-Text $path
    foreach ($line in ($content -split "`r?`n")) {
        $needle = $line.Trim()
        if ($needle -eq '') { continue }
        if ($text.IndexOf($needle, [System.StringComparison]::Ordinal) -lt 0) { $missing += $needle }
    }
    return $missing
}

function Get-FirstLine([string]$text) {
    if ([string]::IsNullOrEmpty($text)) { return '' }
    $parts = $text -split "`r?`n"
    $line = $parts[0].Trim()
    if ($line.Length -gt 160) { $line = $line.Substring(0, 160) + '...' }
    return $line
}

function Invoke-Cmd([string]$cmdLine) {
    cmd.exe /c $cmdLine | Out-Null
    return $LASTEXITCODE
}

if (-not (Test-Path -LiteralPath $compiler)) {
    Write-Host ("ОШИБКА: компилятор не найден: {0}" -f $compiler)
    exit 1
}

$ok = 0
$fail = 0
$failList = New-Object System.Collections.ArrayList

function Add-Fail([string]$name, [string]$reason, [string]$detail, [string]$stderrBrief) {
    $script:fail++
    [void]$script:failList.Add(("{0}: {1}" -f $name, $reason))
    Write-Host ("FAIL {0}: {1}" -f $name, $reason)
    if ($detail) { Write-Host ("     " + $detail) }
    if ($stderrBrief) { Write-Host ("     stderr: " + $stderrBrief) }
}

# ------------------------------ встроенные проверки CLI ------------------------------

# 1) --version
$verOut = Join-Path $artifacts 'cli_version.out'
$verErr = Join-Path $artifacts 'cli_version.err'
$verCode = Invoke-Cmd ('"' + $python + '" "' + $compiler + '" --version > "' + $verOut + '" 2> "' + $verErr + '"')
$verStdout = Read-Text $verOut
$verStderr = Read-Text $verErr
Write-Host ("Компилятор: {0}" -f (Get-FirstLine ($verStdout + "`n" + $verStderr)))
if ($verCode -eq 0 -and $verStdout.Contains('QnQ 2.2')) {
    $ok++
    Write-Host 'OK cli_version'
} else {
    Add-Fail 'cli_version' ("--version не печатает QnQ 2.2 (exit {0})" -f $verCode) '' (Get-FirstLine ($verStdout + "`n" + $verStderr))
}

# 2) несуществующий файл: exit 1, без traceback
$missOut = Join-Path $artifacts 'cli_missing.out'
$missErr = Join-Path $artifacts 'cli_missing.err'
$missFile = Join-Path $testsDir 'no_such_source_file.qnq'
$missCode = Invoke-Cmd ('"' + $python + '" "' + $compiler + '" "' + $missFile + '" --compile -q > "' + $missOut + '" 2> "' + $missErr + '"')
$missStderr = Read-Text $missErr
if ($missCode -eq 1 -and $missStderr.Contains('не найден') -and (-not $missStderr.Contains('Traceback'))) {
    $ok++
    Write-Host 'OK cli_missing_file'
} else {
    Add-Fail 'cli_missing_file' ("ожидался exit 1 + 'не найден' без traceback (exit {0})" -f $missCode) '' (Get-FirstLine $missStderr)
}

# 3) --run возвращает код программы
$runSrc = Join-Path $artifacts 'cli_run_exit.qnq'
[System.IO.File]::WriteAllText($runSrc, "Return; 7`n", (New-Object System.Text.UTF8Encoding($false)))
$cliRunOut = Join-Path $artifacts 'cli_run_exit.out'
$cliRunErr = Join-Path $artifacts 'cli_run_exit.err'
$cliRunCode = Invoke-Cmd ('"' + $python + '" "' + $compiler + '" "' + $runSrc + '" --run -q > "' + $cliRunOut + '" 2> "' + $cliRunErr + '"')
$cliRunStderr = Read-Text $cliRunErr
if ($cliRunCode -eq 7 -and (-not $cliRunStderr.Contains('Traceback'))) {
    $ok++
    Write-Host 'OK cli_run_exit'
} else {
    Add-Fail 'cli_run_exit' ("--run должен вернуть код программы 7, получен {0}" -f $cliRunCode) '' (Get-FirstLine $cliRunStderr)
}

# ------------------------------ основные тесты ------------------------------

$qnqFiles = @(Get-ChildItem -LiteralPath $testsDir -File -Filter '*.qnq' | Sort-Object Name)
Write-Host ("Найдено тестов: {0}" -f $qnqFiles.Count)
Write-Host ("Артефакты прогона: {0}" -f $artifacts)
Write-Host ''

foreach ($qnq in $qnqFiles) {
    $name = [System.IO.Path]::GetFileNameWithoutExtension($qnq.Name)
    $base = Join-Path $testsDir $name
    $expectErrorFile = $base + '.expect_error'
    $expectedFile = $base + '.expected'
    $hasExpectError = Test-Path -LiteralPath $expectErrorFile
    $hasExpected = Test-Path -LiteralPath $expectedFile
    $hasExpectRunError = Test-Path -LiteralPath ($base + '.expect_run_error')
    if (-not $hasExpectError -and -not $hasExpected -and -not $hasExpectRunError) {
        Write-Host ("ПРОПУСК {0} (нет .expected/.expect_error/.expect_run_error)" -f $name)
        continue
    }

    $compileOut = Join-Path $artifacts ($name + '.compile.out')
    $compileErr = Join-Path $artifacts ($name + '.compile.err')
    $cFile = Join-Path $artifacts ($name + '.c')
    $compileCmd = '"' + $python + '" "' + $compiler + '" "' + $qnq.FullName + '" -o "' + $cFile + '" --compile -q > "' + $compileOut + '" 2> "' + $compileErr + '"'
    $code = Invoke-Cmd $compileCmd
    $compileStderr = Read-Text $compileErr

    $reason = $null
    $detail = ''
    $brief = ''

    if ($hasExpectError) {
        # ---- негативный тест компиляции ----
        if ($compileStderr.Contains('Traceback')) {
            $reason = 'в stderr traceback вместо диагностики'
            $brief = Get-FirstLine $compileStderr
        } elseif ($code -ne 1) {
            $reason = ("ожидался exit 1, получен {0}" -f $code)
            $brief = Get-FirstLine $compileStderr
        } else {
            $missing = @(Get-MissingSubstrings $expectErrorFile $compileStderr)
            if ($missing.Count -gt 0) {
                $reason = ('в stderr нет: ' + ($missing -join ' | '))
                $brief = Get-FirstLine $compileStderr
            }
        }
    } else {
        # ---- позитивный тест: компиляция, затем запуск ----
        $expectWarnFile = $base + '.expect_warn'
        $hasExpectWarn = Test-Path -LiteralPath $expectWarnFile

        if ($compileStderr.Contains('Traceback')) {
            $reason = 'в stderr traceback при компиляции'
            $brief = Get-FirstLine $compileStderr
        } elseif ($code -ne 0) {
            $reason = ("компиляция/сборка: exit {0}" -f $code)
            $brief = Get-FirstLine $compileStderr
        } elseif (-not $hasExpectWarn -and ($compileStderr -match '(?i)(warning:|предупреждение:)')) {
            $reason = 'предупреждения при компиляции (их быть не должно)'
            foreach ($line in ($compileStderr -split "`r?`n")) {
                if ($line -match '(?i)(warning:|предупреждение:)') { $brief = Get-FirstLine $line; break }
            }
        } else {
            $exe = Join-Path $artifacts ($name + '.exe')
            if (-not (Test-Path -LiteralPath $exe)) {
                $reason = 'исполняемый файл не создан'
            } else {
                $stdinPath = $base + '.stdin'
                if (-not (Test-Path -LiteralPath $stdinPath)) { $stdinPath = $emptyIn }
                $runOut = Join-Path $artifacts ($name + '.run.out')
                $runErr = Join-Path $artifacts ($name + '.run.err')
                # Аргументы программы: по одному на строку в <имя>.args
                $argText = ''
                $argsFile = $base + '.args'
                if (Test-Path -LiteralPath $argsFile) {
                    foreach ($argLine in @(Get-Content -LiteralPath $argsFile -Encoding UTF8)) {
                        if ([string]::IsNullOrEmpty($argLine)) { continue }
                        $argText += ' "' + ($argLine -replace '"', '\"') + '"'
                    }
                }
                $runCmd = 'cd /d "' + $workDir + '" && "' + $exe + '"' + $argText + ' < "' + $stdinPath + '" > "' + $runOut + '" 2> "' + $runErr + '"'

                $expectRunErrorFile = $base + '.expect_run_error'
                $expectExitFile = $base + '.expect_exit'
                $expectsRunError = Test-Path -LiteralPath $expectRunErrorFile
                $expectsExitCode = Test-Path -LiteralPath $expectExitFile

                # Ретрай на редкий Windows-флейк: только что собранный .exe иногда
                # не успевает открыться (антивирус/сканер), cmd возвращает 1 без вывода.
                $runAttempt = 0
                do {
                    $runAttempt++
                    $runCode = Invoke-Cmd $runCmd
                    $runStdout = Read-Text $runOut
                    $runStderr = Read-Text $runErr
                    $transient = ($runCode -ne 0 -and $runAttempt -lt 3 -and
                        -not $expectsRunError -and -not $expectsExitCode -and
                        $runStderr -eq '')
                    if ($transient) { Start-Sleep -Milliseconds 200 }
                } while ($transient)

                if (Test-Path -LiteralPath $expectRunErrorFile) {
                    if ($runCode -eq 0) {
                        $reason = 'ожидалась рантайм-ошибка, но программа завершилась с кодом 0'
                    } else {
                        $missing = @(Get-MissingSubstrings $expectRunErrorFile $runStderr)
                        if ($missing.Count -gt 0) {
                            $reason = ('в stderr программы нет: ' + ($missing -join ' | '))
                            $brief = Get-FirstLine $runStderr
                        }
                    }
                } else {
                    if (Test-Path -LiteralPath $expectExitFile) {
                        $wantText = (Read-Text $expectExitFile).Trim()
                        $want = 0
                        [void][int]::TryParse($wantText, [ref]$want)
                        if ($runCode -ne $want) {
                            $reason = ("код возврата программы {0}, ожидался {1}" -f $runCode, $want)
                            $brief = Get-FirstLine $runStderr
                        }
                    } elseif ($runCode -ne 0) {
                        $reason = ("программа завершилась с кодом {0}" -f $runCode)
                        $brief = Get-FirstLine $runStderr
                    }

                    if (-not $reason) {
                        $expLines = @(Get-NormLines (Read-Text $expectedFile))
                        $actLines = @(Get-NormLines $runStdout)
                        if ($expLines.Count -ne $actLines.Count) {
                            $reason = ("stdout: строк {0}, ожидалось {1}" -f $actLines.Count, $expLines.Count)
                        } else {
                            for ($i = 0; $i -lt $expLines.Count; $i++) {
                                if ($expLines[$i] -cne $actLines[$i]) {
                                    $expShow = $expLines[$i]; $actShow = $actLines[$i]
                                    if ($expShow.Length -gt 120) { $expShow = $expShow.Substring(0, 120) + '...' }
                                    if ($actShow.Length -gt 120) { $actShow = $actShow.Substring(0, 120) + '...' }
                                    $reason = ("stdout: строка {0}: получено [{1}], ожидалось [{2}]" -f ($i + 1), $actShow, $expShow)
                                    break
                                }
                            }
                        }
                    }
                }

                if (-not $reason -and $hasExpectWarn) {
                    $combined = $compileStderr + "`n" + $runStderr
                    $missingWarn = @(Get-MissingSubstrings $expectWarnFile $combined)
                    if ($missingWarn.Count -gt 0) {
                        $reason = ('нет предупреждения: ' + ($missingWarn -join ' | '))
                    }
                }
            }
        }
    }

    if ($reason) {
        Add-Fail $name $reason $detail $brief
    } else {
        $ok++
        Write-Host ("OK {0}" -f $name)
    }
}

Write-Host ''
Write-Host ("ИТОГО: {0} OK, {1} FAIL" -f $ok, $fail)
if ($fail -gt 0) {
    Write-Host 'Падения:'
    foreach ($f in $failList) { Write-Host ('  ' + $f) }
    exit 1
}
exit 0
