import sys
from pathlib import Path

from PySide6.QtGui import QIcon, QPixmap

from . import ico as ico_file


def asset_path(name):
    meipass = getattr(sys, "_MEIPASS", "")
    folders = [Path(meipass) / "assets"] if meipass else []
    folders.append(Path(__file__).resolve().parent.parent / "assets")
    for folder in folders:
        path = folder / name
        if path.exists():
            return path
    return None


APP_ICON = None           # frameless-окно для панели задач берёт иконку само


def load_icon(path):
    """non-null QIcon не гарантирует читаемый ICO: проверяем availableSizes()."""
    icon = QIcon(str(path))
    # на Windows панель задач берёт значок не только из setWindowIcon()
    icon.addFile(str(path))
    if icon.availableSizes():
        return icon
    fallback = QIcon()
    for _width, _height, data in ico_file.entries(path):
        pixmap = QPixmap()
        if pixmap.loadFromData(data, "PNG"):
            fallback.addPixmap(pixmap)
    if fallback.availableSizes():
        fallback.addFile(str(path))
        return fallback
    print(f"Значок: {path.name} ({path.stat().st_size} байт) не читается", file=sys.stderr)
    return None


def set_app_icon(app):
    """без него Windows показывает значок Python."""
    global APP_ICON
    path = asset_path("icon.ico")
    if path is None:
        print("Значок: icon.ico не найден рядом с программой", file=sys.stderr)
        return
    APP_ICON = load_icon(path)
    if APP_ICON is not None:
        app.setWindowIcon(APP_ICON)
