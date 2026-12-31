"""Ресурсы приложения: поиск assets и загрузка иконки окна."""
import sys
from pathlib import Path

from PySide6.QtGui import QIcon, QPixmap

from . import ico as ico_file


def asset_path(name):
    """Ищет `assets` рядом с exe в PyInstaller и в корне исходников."""
    meipass = getattr(sys, "_MEIPASS", "")
    folders = [Path(meipass) / "assets"] if meipass else []
    folders.append(Path(__file__).resolve().parent.parent / "assets")
    for folder in folders:
        path = folder / name
        if path.exists():
            return path
    return None


APP_ICON = None           # он же для конкретного окна: frameless-окно берёт иконку сам


def load_icon(path):
    """Проверяет `availableSizes()`: non-null QIcon не гарантирует читаемый ICO;
    fallback собирает значок из PNG-записей.
    """
    icon = QIcon(str(path))
    # addFile() регистрирует сам файл: на Windows панель задач берёт значок не
    # только из setWindowIcon(), и без этого шага окно нередко остаётся дефолтным.
    icon.addFile(str(path))
    sizes = " ".join(f"{size.width()}x{size.height()}" for size in icon.availableSizes())
    if sizes:
        print(f"Значок: {path.name}, размеры {sizes}", file=sys.stderr)
        return icon
    fallback = QIcon()
    for _width, _height, data in ico_file.entries(path):
        pixmap = QPixmap()
        if pixmap.loadFromData(data, "PNG"):
            fallback.addPixmap(pixmap)
    sizes = " ".join(f"{size.width()}x{size.height()}" for size in fallback.availableSizes())
    if sizes:
        print(f"Значок: Qt не прочитал {path.name} как ICO, собран из PNG-записей: {sizes}",
              file=sys.stderr)
        fallback.addFile(str(path))
        return fallback
    print(f"Значок: {path.name} ({path.stat().st_size} байт) не читается", file=sys.stderr)
    return None


def set_app_icon(app):
    """Значок окна и панели задач: без него Windows показывает значок Python."""
    global APP_ICON
    path = asset_path("icon.ico")
    if path is None:
        print("Значок: icon.ico не найден рядом с программой", file=sys.stderr)
        return
    where = "сборка" if getattr(sys, "frozen", False) else "исходники"
    print(f"Значок: ищу в {where}, файл {path}", file=sys.stderr)
    APP_ICON = load_icon(path)
    if APP_ICON is not None:
        app.setWindowIcon(APP_ICON)
