# QnQ 2.2 для VS Code

Расширение даёт подсветку синтаксиса `.qnq`-файлов для языка **QnQ 2.2**
(`Set`, `SetTo;`, `Ask;`, `Run;`, `Repeat`, `Break;`, `Continue;`, `Length;`,
`Connect;`, типы `number`/`decimal`/`text`/`list`, разделитель инструкций `\`).

Дополнительно подсвечиваются:

* **логические операторы** `&&`, `||`, `!` (не путаются с `!=`);
* **встроенные функции** QnQ 2.1/2.2:
  * строки: `CharCode`, `Chr`, `Substr`, `IndexOf`, `ParseInt`, `ToText`,
    `Trim`, `Replace`, `StartsWith`, `EndsWith`, `ToLower`, `ToUpper`,
    `ParseDecimal`;
  * файлы: `OpenRead`, `OpenWrite`, `OpenAppend`, `ReadLine`, `ReadAll`, `Eof`,
    `Seek`, `FileSize`, `Exists`, `Write`, `WriteLine`, `Close`;
  * вывод и управление: `WriteOut`, `WriteOutLine`, `Fail`, `Exit`,
    `ArgCount`, `Arg`;
* **массивы заданного размера:** `Set number|decimal|text Имя[N];`
  (имя типа и имя массива выделяются отдельно).

## Локальная установка

1. Скопируйте папку `QnQ-Lang-Ext` в `%USERPROFILE%\.vscode\extensions\qnq-2.2.0`.
2. Перезапустите VS Code и откройте любой `.qnq`-файл.

Расширение не публикуется в Marketplace — это локальная подсветка из репозитория.

## Запуск программ

Для запуска в один клик удобно использовать расширение **Code Runner**
(см. раздел «VS Code и Code Runner» в основном README проекта).
