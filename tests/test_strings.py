"""Проверка ключей и переводов интерфейса в `strings.py`.

    python tests/test_strings.py
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import _console  # noqa: E402

_console.enable()
from app import strings  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
USED_BY = re.compile(r'\bt\(\s*"([a-z][a-z0-9_]*)"')
MENTIONED = re.compile(r"""["']([a-z][a-z0-9_]*)["']""")  # и в f-строке тоже
FAILS = []


def check(name, got, want):
    ok = got == want
    tail = "" if ok else f" — ожидалось {want}"
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {got}{tail}")
    if not ok:
        FAILS.append(name)


print("-- 1) язык по умолчанию и список языков --")
check("английский по умолчанию", strings.DEFAULT, "en")
check("языки описаны", sorted(strings.LANGUAGES), sorted(strings.TEXTS))
check("наборы ключей совпадают", sorted(strings.TEXTS["en"]), sorted(strings.TEXTS["ru"]))

print("\n-- 2) все ключи из кода переведены --")
used, mentioned = set(), set()
FILES = sorted((ROOT / "app").glob("*.py")) + sorted(ROOT.glob("*.py"))
for path in FILES:
    if path.name in ("test_strings.py", "strings.py"):
        continue
    text = path.read_text(encoding="utf-8")
    used |= set(USED_BY.findall(text))
    mentioned |= set(MENTIONED.findall(text))
print("     ключей в коде:", len(used), "| упомянутых строк:", len(mentioned))
for code in sorted(strings.TEXTS):
    missing = sorted(used - set(strings.TEXTS[code]))
    check(f"нет в `{code}`", missing, [])

print("\n-- 3) неиспользуемых ключей не осталось --")
unused = sorted(set(strings.TEXTS["en"]) - mentioned)
check("ключи в запасе", unused, [])

print("\n-- 4) тексты на месте --")
empty = [key for key in ("en", "ru") for k, v in strings.TEXTS[key].items() if not v.strip()]
check("пустых строк нет", empty, [])
placeholders = lambda code: sorted(re.findall(r"\{(\w+)\}", "".join(
    strings.TEXTS[code].values())))
check("подстановки совпадают", placeholders("en"), placeholders("ru"))
check("тексты выбранного языка", strings.texts("xx") is strings.texts("en"), True)
check("незнакомый язык — английский", strings.texts("xx")["start"],
      strings.texts("en")["start"])

print()
print("ИТОГ:", "все проверки пройдены" if not FAILS else f"провалено {len(FAILS)}: {FAILS}")
sys.exit(1 if FAILS else 0)
