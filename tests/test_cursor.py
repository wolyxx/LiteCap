"""Проверка преобразования курсора в координаты предпросмотра (`cursor.py`).

Арифметика `placement()` проверяется без Windows; GDI на не-Windows недоступно.

    python tests/test_cursor.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import _console  # noqa: E402

_console.enable()
from app import cursor  # noqa: E402

FAILS = []


def check(name, got, want, tolerance=None):
    ok = abs(got - want) <= tolerance if tolerance is not None else got == want
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {got}"
          + ("" if ok else f" — ожидалось {want}" + (f"±{tolerance}" if tolerance else "")))
    if not ok:
        FAILS.append(name)


def center(*args, **kwargs):
    return cursor.placement(*args, **kwargs)


print("-- 1) обычная Full HD, предпросмотр 320x180 (масштаб 1/6) --")
box = center((960, 540), (0, 0), (32, 32), (1920, 1080), (320, 180))
print(f"     прямоугольник: {box}")
check("центр экрана в центре предпросмотра", box[:2], (160, 90))
check("размер курсора уменьшен", box[2], 5)

print("\n-- 2) точка привязки (hotspot) --")
# Курсор стоит кончиком в (960, 540); картинка смещена на (11, 4) от кончика.
box = center((960, 540), (11, 4), (32, 32), (1920, 1080), (320, 180))
print(f"     прямоугольник: {box}")
check("картинка сдвинута на hotspot по x", box[0], round((960 - 11) / 6))
check("картинка сдвинута на hotspot по y", box[1], round((540 - 4) / 6))
cone = center((960, 540), (0, 0), (32, 32), (1920, 1080), (320, 180))
check("без привязки кончик не в той точке", box[0] != cone[0], True)

print("\n-- 3) кадр не равен размеру экрана (DPI 150%) --")
# На масштабе 150% Qt может отдать кадр 1280x720, а Windows сообщает физические
# пиксели. Масштаб считается ПО КАДРУ, поэтому смещение не появляется.
box = center((960, 540), (0, 0), (32, 32), (1280, 720), (320, 180))
print(f"     прямоугольник: {box}")
check("масштаб взят из размера кадра", box, (240, 135, 8, 8))
check("центр кадра остался в центре", (box[0] + box[2] / 2, box[1] + box[3] / 2), (244, 139))

print("\n-- 4) предпросмотр с полями (не та же пропорция) --")
# Кадр 1920x1080 в квадратную область 400x400: вписывается по ширине,
# масштаб один для обеих осей, иначе курсор уедет по вертикали.
box = center((1920 - 1, 1080 - 1), (0, 0), (32, 32), (1920, 1080), (400, 400))
scale = 400 / 1920
check("правый нижний угол на месте", box[0], round((1920 - 1) * scale), 1)
check("масштаб по высоте такой же", box[1], round((1080 - 1) * scale), 1)
check("пропорция сохранена", box[2] / box[3], 1.0, 0.2)

print("\n-- 5) курсор вне захваченного экрана --")
check("левее нулями", center((-5, 100), (0, 0), (32, 32), (1920, 1080), (320, 180)), None)
check("ниже экрана", center((100, 1080), (0, 0), (32, 32), (1920, 1080), (320, 180)), None)
check("правее экрана", center((1920, 100), (0, 0), (32, 32), (1920, 1080), (320, 180)), None)

print("\n-- 6) вырожденные размеры --")
check("пустой кадр", center((10, 10), (0, 0), (32, 32), (0, 0), (320, 180)), None)
check("пустой предпросмотр", center((10, 10), (0, 0), (32, 32), (1920, 1080), (0, 0)), None)
box = center((960, 540), (0, 0), (32, 32), (1920, 1080), (10, 6))
check("крошечный предпросмотр не обнуляется", box[2] >= 1 and box[3] >= 1, True)

print("\n-- 7) non-Windows: доступ к Windows API не ломает предпросмотр --")
check("state() без Windows", cursor.state(), None)
check("pixels() без Windows", cursor.pixels(1), None)

print()
print("ИТОГ:", "все проверки пройдены" if not FAILS else f"провалено {len(FAILS)}: {FAILS}")
sys.exit(1 if FAILS else 0)
