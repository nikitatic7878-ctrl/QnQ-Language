# Компилятор QnQ внутри Perfix

Да, теперь QnQ можно компилировать **прямо в Perfix**, без компьютера: в
образе лежат компилятор QnQ → C (`QnQCompiler.elf`, он же self-hosted
`selfhost/qnqc.qnq`) и Tiny C Compiler 0.9.28rc для Perfix (пакет `tcc` из
репозитория Densikasrv). Цепочка:

```
input.qnq  --QnQCompiler-->  output.c  --tcc -static-->  ELF  --exec-->  программа
```

## Проверенный сценарий (в консоли Perfix)

```
exit
cdpart a1
cd /apps/qnqcompiler
write input.qnq Tell; "Hello from QnQ compiler!"
exec /dsk/a1/apps/qnqcompiler/QnQCompiler.elf
exec /dsk/a1/usr/bin/tcc -static -o app output.c
exec /dsk/a1/apps/qnqcompiler/app
```

Последняя команда печатает `Hello from QnQ compiler!` — это уже обычная
программа QnQ, скомпилированная внутри Perfix.

Важно: `tcc` **обязательно** с `-static`, иначе Perfix откажется загружать
ELF: `dynamic or PIE ELF is not supported`.

## Где что лежит

| Путь на диске | Что это |
|---|---|
| `/apps/qnqcompiler/QnQCompiler.elf` | компилятор QnQ → C (self-hosted qnqc) |
| `/apps/qnqcompiler/input.qnq` | входной файл (фиксированное имя) |
| `/apps/qnqcompiler/output.c` | результат работы компилятора |
| `/usr/bin/tcc` | Tiny C Compiler для Perfix |
| `/usr/lib/tcc/include`, `libc.a`, `libtcc1.a` | окружение TCC (plibc) |

`QnQCompiler` читает `input.qnq` из текущего каталога и пишет `output.c` туда
же. `tcc` тоже пишет результат в текущий каталог.

## Что поддерживает компилятор внутри Perfix

Это тот же `selfhost/qnqc.qnq`, что и раньше: `Tell;`, `Set`/`SetTo;`,
`Ask;` (через `fgets`/`strtoll`), текстовые и числовые переменные,
арифметика/сравнения, `If/OrIf/Or`, `Repeat`, отступы, `#`-комментарии,
диагностика с номерами строк. Не поддерживаются: `func`, массивы,
`Connect;`, `Length;`, встроенные строковые/файловые функции — для них нужен
полный компилятор QnQ 2.1 на компьютере.

## Как это собрано

1. `python perfix/build.py selfhost/qnqc.qnq --name QnQCompiler --zig zig.exe`
   — компилятор собирается нашим портом в ELF для Perfix.
2. Пакет `tcc` скачивается из репозитория pfpak:
   `https://raw.githubusercontent.com/Densikasrv/pfpak-repo/main/pfpak/fatcat/tcc/`
   (`MANIFEST` + `tcc-0.9.28rc.tar.gz`), распаковывается в `/usr` образа
   (файлы `/usr/bin/tcc` и `/usr/lib/tcc/...`).
3. Образ пересобирается `perfix/disk/build-disk.sh` (или вручную, как в
   README образа).

## Ограничения и лицензии

- Компилятор — подмножество QnQ; генерируемый C рассчитан на plibc.
- TCC распространяется по LGPL-2.1; исходники —
  https://github.com/TinyCC/tinycc (версия 0.9.28rc), бинарник в образе —
  из pfpak-пакета Densikasrv.
- `QnQCompiler` и остальные QnQ-приложения — GPL-3.0, как и сам QnQ.
