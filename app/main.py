"""Точка запуска LiteCap и настройка QApplication."""
import os
import shutil
import sys

if __package__ in (None, ""):      # прямой запуск файла запрещён: используйте python litecap.py
    sys.exit("LiteCap: запускайте python litecap.py в корне репозитория "
             "(или python -m app.main)")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

# Консоль Windows живёт в OEM-кодировке (cp866): кириллица в ней есть, а тире «—» и
# кавычек-ёлочек нет — print() на таком символе падал бы с UnicodeEncodeError.
for _stdio in (sys.stdout, sys.stderr):
    if hasattr(_stdio, "reconfigure"):      # у собранного exe консоли нет вовсе
        _stdio.reconfigure(errors="replace")

from . import resources, strings
from .config import APP_NAME, VERSION
from .window import LiteCap
from .windows import enable_blur, set_app_user_model_id

STYLE = """
* { color: #f2f2f2; font-family: 'Segoe UI'; font-size: 14px; }
QPushButton, QComboBox, QSpinBox { background: rgba(255,255,255,30);
  border: 1px solid rgba(255,255,255,45); border-radius: 10px; padding: 8px 14px; }
QPushButton:hover { background: rgba(255,255,255,60); }
QPushButton:focus { border-color: white; }
QComboBox QAbstractItemView { background: #444; }
#arrow { padding: 0; border: none; background: transparent; font-size: 10px; }
#arrow:hover { background: rgba(255,255,255,45); }
#preview { background: rgba(0,0,0,80); border-radius: 14px; }
#timer { background: rgba(0,0,0,170); border-radius: 8px; padding: 4px 10px; }
"""


def main():
    os.environ.setdefault("QT_MEDIA_BACKEND", "ffmpeg")  # без него нет QScreenCapture
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION)
    resources.set_app_icon(app)
    app.setStyleSheet(STYLE)
    if not shutil.which("ffmpeg"):
        language = QSettings("LiteCap", "LiteCap").value("language", strings.DEFAULT)
        QMessageBox.critical(None, "LiteCap", strings.texts(language)["ffmpeg_missing"])
        return 1
    set_app_user_model_id()        # до создания окна: иначе группа в панели задач
    window = LiteCap()
    window.show()
    window.hwnd = int(window.winId())
    if os.environ.get("LITECAP_NO_BLUR"):
        window.blur = False
        print("Размытие выключено переменной LITECAP_NO_BLUR", file=sys.stderr)
    else:
        enable_blur(window.hwnd)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
