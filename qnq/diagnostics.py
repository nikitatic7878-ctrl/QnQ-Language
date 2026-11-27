# -*- coding: utf-8 -*-
"""Ошибки, предупреждения и форматирование диагностики QnQ.

Все сообщения адресованы человеку и пишутся по-русски. Ошибка компиляции
несёт необязательную позицию в исходнике (файл + номер строки), чтобы
диагностика при Include; указывала на настоящий файл, а не на развёрнутый
текст (дефект D13 версии 1.0).

Формат вывода:

    файл:строка: ошибка: текст
    файл:строка: предупреждение: текст
    ошибка: текст                       # если позиции нет
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


class QnQError(Exception):
    """Ошибка разбора, анализа или трансляции QnQ-кода."""

    def __init__(self, message: str, file: Optional[str] = None,
                 line: Optional[int] = None) -> None:
        super().__init__(message)
        self.message = message
        self.file = file
        self.line = line

    def format(self) -> str:
        """Строка диагностики в формате ``файл:строка: ошибка: текст``."""
        if self.file and self.line:
            return f"{self.file}:{self.line}: ошибка: {self.message}"
        if self.line:
            return f"строка {self.line}: ошибка: {self.message}"
        return f"ошибка: {self.message}"

    def __str__(self) -> str:  # pragma: no cover - используется в traceback
        return self.format()


@dataclass
class Warning:
    """Предупреждение компилятора (не прерывает сборку)."""

    message: str
    file: Optional[str] = None
    line: Optional[int] = None

    def format(self) -> str:
        if self.file and self.line:
            return f"{self.file}:{self.line}: предупреждение: {self.message}"
        if self.line:
            return f"строка {self.line}: предупреждение: {self.message}"
        return f"предупреждение: {self.message}"
