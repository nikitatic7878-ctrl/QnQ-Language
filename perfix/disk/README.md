# Готовый диск с QnQ для Perfix

В каталоге лежит `qnq-apps.img.zip` — ext4-образ диска (64 МБ), который можно
подключить к Perfix вторым диском и сразу запускать QnQ-приложения.

SHA256: `5a9b9297ab8372ccd57a5cc12c7f91c4fd6d7bbbb1340d45b105c4514f496427`.

```
qnq-apps.img
├── apps/
│   ├── calculator/   Calculator.elf, APP.MANIFEST, icon.bmp, calculator.qnq
│   ├── hello/        Hello.elf, APP.MANIFEST, icon.bmp, hello.qnq
│   ├── report/       Report.elf, APP.MANIFEST, icon.bmp, report.qnq
│   ├── versyx/       VersyxOne.elf, APP.MANIFEST, icon.bmp   (QnQ Versyx One)
│   └── qnqcompiler/  QnQCompiler.elf, APP.MANIFEST, icon.bmp (QnQ -> C)
└── usr/
    ├── bin/tcc       Tiny C Compiler 0.9.28rc для Perfix
    └── lib/tcc/      include/, libc.a, libtcc1.a, crt*.o
```

Образ содержит MBR и один раздел ext4, размеченный под требования загрузчика
Perfix: без `64bit`, `metadata_csum`, `flex_bg`, `dir_index` и журнала —
именно такой набор функций понимает ext4-драйвер ядра (`kernel/src/fs/ext4`).

## Быстрый запуск

1. Распакуйте образ и положите рядом с `perfix-min.iso`:

   ```bash
   unzip qnq-apps.img.zip
   ```

2. Запустите QEMU (Linux):

   ```bash
   qemu-system-i386 -m 128 \
     -cdrom perfix-min.iso \
     -drive file=qnq-apps.img,format=raw,if=ide,index=0 \
     -boot order=d
   ```

   Windows:

   ```bat
   qemu-system-i386.exe -m 128 ^
     -cdrom perfix-min.iso ^
     -drive file=qnq-apps.img,format=raw,if=ide,index=0 ^
     -boot order=d
   ```

   Или используйте `perfix/run-perfix.cmd` (Windows) / `perfix/run-perfix.sh`.

## Что делать внутри Perfix

ISO грузится в PDesk с открытым pterm. **Сначала выберите раздел, потом
запускайте PDesk** — иначе иконок приложений не будет:

```
exit            # закрыть PDesk, попасть в консольный шелл
cdpart a1       # выбрать ext4-раздел нашего диска (виден в listpart)
guinit          # снова запустить PDesk
```

В доке появятся иконки `Q` (Hello), `Report`, `Calculator` и оранжевая **`V`**
(QnQ Versyx One). Клик по `V` открывает редактор; по умолчанию он работает с
`/apps/versyx/main.qnq` на этом же разделе (`Ctrl+S` — сохранить, `Ctrl+Q` —
выход, `Esc` — сохранить и выйти).

Консольные приложения из pterm или консоли — только с префиксом `/dsk/a1/`:

```
exec /dsk/a1/apps/hello/Hello.elf
exec /dsk/a1/apps/calculator/Calculator.elf
```

Путь `/apps/...` в `exec` не работает: оболочка ищет исполняемые файлы на
системном разделе, а не на выбранном. `ls`, `cat`, `cp` при этом прекрасно
работают и с `/apps/...`.

## Пересобрать образ самому

На Linux (нужны `parted`, `e2fsprogs`, `sudo`):

```bash
python perfix/build.py --editor --zig /path/to/zig
python perfix/build.py perfix/examples/hello.qnq --name Hello --zig /path/to/zig
# ... report, calculator

bash perfix/disk/build-disk.sh          # создаст perfix-disk.img из build/perfix
```

Скрипт создаёт MBR, ext4 с совместимыми функциями и копирует `build/perfix/*`
в `/apps`.

## Компилятор QnQ прямо в Perfix

В образе есть `QnQCompiler.elf` (QnQ → C) и TCC. Полный цикл (проверено):

```
exit
cdpart a1
cd /apps/qnqcompiler
write input.qnq Tell; "Hello from QnQ compiler!"
exec /dsk/a1/apps/qnqcompiler/QnQCompiler.elf
exec /dsk/a1/usr/bin/tcc -static -o app output.c
exec /dsk/a1/apps/qnqcompiler/app
```

Последняя команда печатает `Hello from QnQ compiler!`. Флаг `-static` у TCC
обязателен: Perfix не грузит PIE/динамические ELF.

Подробности и ограничения — [`perfix/compiler/README.md`](../compiler/README.md).

## Проверено

- `listpart` в Perfix видит раздел: `a1 (1) disk 1 ext4 LBA 2048 sectors 129024`.
- `ls /apps` и `cat /apps/hello/APP.MANIFEST` читаются.
- `exec /dsk/a1/apps/hello/Hello.elf` запускает QnQ-программу и печатает её вывод.
- В доке PDesk после `cdpart a1` + `guinit` появляются иконки приложений, включая **V**.

Не проверено: живое нажатие на иконку в доке и полноценная работа Versyx One
с клавиатуры (PDesk-события ввода) — это первый интерактивный опыт, ждём отчёт.
