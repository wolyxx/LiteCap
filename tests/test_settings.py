"""Проверка сохранения настроек без реальных Qt-виджетов.

    python tests/test_settings.py
"""
import sys
import tempfile
import types
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _console

_console.enable()

# settings.py импортирует виджеты, но эти методы не создают их. Подставляем модуль,
# чтобы тестировать логику сохранения на Linux без libGL.
qt_widgets = types.ModuleType("PySide6.QtWidgets")


class Dummy:
    pass


for name in ("QAbstractSpinBox", "QCheckBox", "QComboBox", "QFormLayout", "QHBoxLayout",
             "QLabel", "QPushButton", "QSpinBox", "QTabWidget", "QVBoxLayout", "QWidget"):
    setattr(qt_widgets, name, Dummy)
qt_widgets.QDialog = type("QDialog", (object,), {})


class FileDialog:
    getExistingDirectory = staticmethod(lambda *args: "")


qt_widgets.QFileDialog = FileDialog
sys.modules["PySide6.QtWidgets"] = qt_widgets
from app import settings as settings_module

FAILS = []


def check(name, got, want):
    ok = got == want
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {got}"
          + ("" if ok else f" — ожидалось {want}"))
    if not ok:
        FAILS.append(name)


class Store:
    def __init__(self, values):
        self.values = dict(values)

    def value(self, key, default=None, type=None):
        return self.values.get(key, default)

    def setValue(self, key, value):
        self.values[key] = value


class Field:
    def __init__(self, items=(), text="", checked=False, number=0):
        self.items = list(items)
        self.text = text
        self.checked = checked
        self.number = number
        self.index = self.items.index(text) if text in self.items else -1
        self.blocked = False

    def setCurrentText(self, text):
        self.text = text
        self.index = self.items.index(text) if text in self.items else -1

    def currentText(self):
        return self.text

    def setChecked(self, checked):
        self.checked = checked

    def isChecked(self):
        return self.checked

    def setValue(self, number):
        self.number = number

    def value(self):
        return self.number

    def blockSignals(self, blocked):
        self.blocked = blocked

    def clear(self):
        self.items = []
        self.text = ""
        self.index = -1

    def addItems(self, items):
        self.items.extend(items)
        if self.items and self.index < 0:
            self.setCurrentIndex(0)

    def findText(self, text):
        return self.items.index(text) if text in self.items else -1

    def setCurrentIndex(self, index):
        self.index = index
        self.text = self.items[index] if 0 <= index < len(self.items) else ""


def make_settings(store):
    settings = object.__new__(settings_module.Settings)
    settings.store = store
    settings.window = SimpleNamespace(folder=Path.home() / "Videos" / "LiteCap")
    settings.fps = Field(("60", "30"), "60")
    settings.encoder = Field()
    settings.zero_copy = Field(checked=False)
    settings.quality = Field(number=5)
    settings.sound = Field(checked=True)
    settings.t = lambda key: key
    return settings


with tempfile.TemporaryDirectory(prefix="litecap-settings-") as folder:
    root = Path(folder)
    saved_folder = root / "saved"
    store = Store({
        "fps": "30",
        "zero_copy": True,
        "quality": 8,
        "sound": False,
        "folder": str(saved_folder),
        "encoder": "NVIDIA H.264",
    })
    settings = make_settings(store)

    print("-- загрузка настроек --")
    settings.load_general_settings()
    check("FPS восстановлен", settings.fps.currentText(), "30")
    check("zero-copy восстановлен", settings.zero_copy.isChecked(), True)
    check("качество восстановлено", settings.quality.value(), 8)
    check("звук восстановлен", settings.sound.isChecked(), False)
    check("каталог восстановлен", settings.window.folder, saved_folder)
    check("каталог создан", saved_folder.is_dir(), True)

    settings.fill_encoders(["CPU H.264", "NVIDIA H.264"])
    check("кодировщик восстановлен", settings.encoder.currentText(), "NVIDIA H.264")
    check("сигналы заблокированы при заполнении", settings.encoder.blocked, False)

    print("\n-- сохранение изменений --")
    settings.encoder.setCurrentIndex(0)
    settings.save_encoder()
    settings.fps.setCurrentIndex(0)
    settings.save_fps()
    settings.zero_copy.setChecked(False)
    settings.save_zero_copy()
    settings.quality.setValue(3)
    settings.save_quality()
    settings.sound.setChecked(True)
    settings.save_sound()
    check("encoder сохранён", store.values["encoder"], "CPU H.264")
    check("fps сохранён", store.values["fps"], "60")
    check("zero_copy сохранён", store.values["zero_copy"], False)
    check("quality сохранено", store.values["quality"], 3)
    check("sound сохранён", store.values["sound"], True)

    chosen = root / "chosen"
    original_dialog = settings_module.QFileDialog.getExistingDirectory
    settings_module.QFileDialog.getExistingDirectory = staticmethod(lambda *args: str(chosen))
    try:
        settings.choose_folder()
    finally:
        settings_module.QFileDialog.getExistingDirectory = original_dialog
    check("новый каталог применён", settings.window.folder, chosen)
    check("новый каталог сохранён", store.values["folder"], str(chosen))

print()
print("ИТОГ:", "настройки сохраняются" if not FAILS else f"провалено {len(FAILS)}: {FAILS}")
sys.exit(1 if FAILS else 0)
