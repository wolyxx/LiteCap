"""Поддержка кириллицы в консоли Windows.

`errors="replace"` сохраняет кодировку консоли и заменяет неподдерживаемые знаки.
"""
import sys


def enable():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):        # нет консоли (собранный exe) — пропускаем
            stream.reconfigure(errors="replace")
