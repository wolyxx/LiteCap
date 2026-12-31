# в консоли Windows не все знаки печатаются: errors="replace" сохраняет кодировку
import sys


def enable():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):        # нет консоли (собранный exe) — пропускаем
            stream.reconfigure(errors="replace")
