"""Проверка разбора ICO (`ico.py`) на иконке репозитория и синтетических файлах.

    python tests/test_icon.py
"""
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import _console  # noqa: E402

_console.enable()
from app import ico  # noqa: E402

FAILS = []


def check(name, got, want):
    ok = got == want
    tail = "" if ok else f" — ожидалось {want}"
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {got}{tail}")
    if not ok:
        FAILS.append(name)


def build(entries, kind=1, reserved=0, truncate=None):
    """Файл ICO из записей [(ширина, высота, данные)] — для проверки разбора."""
    head = struct.pack("<HHH", reserved, kind, len(entries))
    body, catalog = b"", b""
    for width, height, data in entries:
        catalog += struct.pack("<BBBBHHII", width % 256, height % 256, 0, 0, 1, 32,
                               len(data), 6 + len(entries) * 16 + len(body))
        body += data
    raw = head + catalog + body
    return raw[:truncate] if truncate else raw


def png(size):
    """Минимальный PNG-заголовок с нужной шириной — для разбора достаточно IHDR."""
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(
        ">IIBBBBB", size, size, 8, 6, 0, 0, 0)


PNG16, PNG32 = png(16), png(32)
BMP4 = b"(\x00\x00\x00" + struct.pack("<iiHHIIiiII", 4, 8, 1, 32, 0, 0, 0, 0, 0, 0)
BMP4 += b"\x00" * 128

folder = Path(tempfile.mkdtemp(prefix="litecap-ico-"))
path = Path(__file__).resolve().parents[1] / "assets" / "icon.ico"

print("-- 1) настоящий icon.ico из репозитория --")
check("файл на месте", path.exists(), True)
got = ico.entries(path)
print("     размеры:", [(w, h) for w, h, _ in got])
check("все записи — PNG", all(data[:4] == b"\x89PNG" for _, _, data in got), True)
check("порядок по возрастанию", [w for w, _h, _ in got], sorted(w for w, _h, _ in got))
check("размеры совпадают с IHDR", all(struct.unpack(">II", data[16:24]) == (w, h)
                                     for w, h, data in got), True)
check("размеров шесть", len(got), 6)

print("\n-- 2) синтетический файл: PNG и BMP вместе --")
temp = folder / "mixed.ico"
temp.write_bytes(build([(32, 32, PNG32), (16, 16, PNG16), (4, 4, BMP4)]))
got = ico.entries(temp)
print("     размеры:", [(w, h) for w, h, _ in got])
check("BMP-запись пропущена", [w for w, _h, _ in got], [16, 32])

print("\n-- 3) битые файлы не роняют --")
temp = folder / "junk.ico"
temp.write_bytes(b"this is not an icon at all")
check("мусор", ico.entries(temp), [])
temp.write_bytes(build([(16, 16, PNG16), (32, 32, PNG32)], kind=2))
check("курсор вместо иконки", ico.entries(temp), [])
raw = build([(16, 16, PNG16), (32, 32, PNG32)])
temp.write_bytes(raw[:len(raw) - 20])       # вторая картинка обрезана, первая цела
check("обрезанный файл", [w for w, _h, _ in ico.entries(temp)], [16])
temp.write_bytes(raw[:12])                  # обрезано внутри каталога
check("каталог обрезан", ico.entries(temp), [])
temp.write_bytes(build([(16, 16, PNG16)], reserved=1))
check("зарезервированное поле не нуль", ico.entries(temp), [])
temp.write_bytes(b"")
check("пустой файл", ico.entries(temp), [])

print("\n-- 4) 256x256 задаётся нулём в каталоге --")
BIG = png(256)
temp = folder / "big.ico"
temp.write_bytes(build([(256, 256, BIG)]))
check("ноль прочитан как 256", [w for w, _h, _ in ico.entries(temp)], [256])

print()
print("ИТОГ:", "все проверки пройдены" if not FAILS else f"провалено {len(FAILS)}: {FAILS}")
sys.exit(1 if FAILS else 0)
