"""Проверка фоновой пробы кодировщиков и звука без Qt-окна.

    python tests/test_probe.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import _console

_console.enable()
from app import probe

FAILS = []


def check(name, got, want):
    ok = got == want
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {got}"
          + ("" if ok else f" — ожидалось {want}"))
    if not ok:
        FAILS.append(name)


class Signal:
    def connect(self, callback):
        self.callback = callback


class FakeJob:
    def __init__(self, work):
        self.work = work
        self.done = Signal()
        self.failed = Signal()
        self.started = False

    def start(self):
        self.started = True


class Widget:
    def __init__(self):
        self.text = ""
        self.enabled = True
        self.items = []

    def setText(self, text):
        self.text = text

    def setEnabled(self, enabled):
        self.enabled = enabled

    def clear(self):
        self.items = []

    def addItems(self, items):
        self.items.extend(items)


class SettingsUI:
    def __init__(self, window):
        self.window = window
        self.filled = 0

    def fill_audio_sources(self):
        self.filled += 1

    def fill_encoders(self, names):
        self.window.encoder.clear()
        self.window.encoder.addItems(names)


class Window:
    def __init__(self):
        self.status = Widget()
        self.record_button = Widget()
        self.encoder = Widget()
        self.settings_ui = SettingsUI(self)
        self.audio_sources = []
        self.probing = False
        self.closing = False
        self.idle_status = 0

    def t(self, key, **fields):
        return key

    def show_idle_status(self):
        self.idle_status += 1


original = probe.Job, probe.encoders.available, probe.audio_capture.available, probe.find_audio_device
try:
    probe.Job = FakeJob
    probe.encoders.available = lambda: ["CPU H.264"]
    probe.audio_capture.available = lambda: True
    probe.find_audio_device = lambda: "dshow"

    window = Window()
    controller = probe.ProbeController(window)
    controller.probe()
    job = window.probe_job
    check("проба запущена", job.started, True)
    check("окно отмечено проверкой", window.probing, True)
    check("кнопка записи заблокирована", window.record_button.enabled, False)
    check("фоновая работа", job.work(), (["CPU H.264"], True, "dshow"))

    job.done.callback(job.work())
    check("результат применён", window.audio_sources,
          [("audio_wasapi", "wasapi"), ("audio_dshow", "dshow")])
    check("кодировщики заполнены", window.encoder.items, ["CPU H.264"])
    check("кнопка записи разблокирована", window.record_button.enabled, True)
    check("проба завершена", window.probing, False)
    check("звуковые источники обновлены", window.settings_ui.filled, 1)
    check("статус обновлён", window.idle_status, 1)

    window.probing = True
    controller.probe_failed()
    check("ошибка пробы снята", window.probing, False)
    check("статус ошибки", window.status.text, "check_failed")

    late_window = Window()
    late_controller = probe.ProbeController(late_window)
    late_controller.probe()
    late_job = late_window.probe_job
    late_window.closing = True
    late_job.done.callback(late_job.work())
    check("результат после закрытия не применяется", late_window.encoder.items, [])
    check("звук после закрытия не меняется", late_window.audio_sources, [])
    check("настройки после закрытия не обновляются", late_window.settings_ui.filled, 0)
    late_controller.probe_failed()
    check("ошибка после закрытия не меняет состояние", late_window.probing, True)
    check("статус после закрытия не меняется", late_window.status.text, "checking")
finally:
    probe.Job, probe.encoders.available, probe.audio_capture.available, probe.find_audio_device = original

print()
print("ИТОГ:", "проверки пробы пройдены" if not FAILS else f"провалено {len(FAILS)}: {FAILS}")
sys.exit(1 if FAILS else 0)
