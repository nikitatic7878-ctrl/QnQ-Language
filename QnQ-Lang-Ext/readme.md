# QnQ 2.1 для VS Code

Расширение даёт подсветку синтаксиса `.qnq`-файлов для языка **QnQ 2.1**
(`Set`, `SetTo;`, `Ask;`, `Run;`, `Repeat`, `Length;`, `Connect;`,
типы `number`/`decimal`/`text`/`list`, разделитель инструкций `\`).

Дополнительно подсвечиваются новые возможности 2.1:

* **встроенные функции:** `CharCode`, `Chr`, `Substr`, `IndexOf`, `ParseInt`,
  `ToText`, `OpenRead`, `OpenWrite`, `ReadLine`, `Eof`, `Write`, `WriteLine`,
  `Close`, `WriteOut`, `WriteOutLine`, `Fail`;
* **массивы заданного размера:** `Set number|decimal|text Имя[N];`
  (имя типа и имя массива выделяются отдельно).

## Локальная установка

1. Скопируйте папку `QnQ-Lang-Ext` в `%USERPROFILE%\.vscode\extensions\qnq-2.1.0`.
2. Перезапустите VS Code и откройте любой `.qnq`-файл.

Расширение не публикуется в Marketplace — это локальная подсветка из репозитория.

## Запуск программ

Для запуска в один клик удобно использовать расширение **Code Runner**
(см. раздел «VS Code и Code Runner» в основном README проекта).
