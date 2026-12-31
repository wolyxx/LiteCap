"""Фоновая проверка кодировщиков и источников звука."""
import subprocess
import sys

from . import audio_capture, encoders
from .config import AUDIO, DSHOW, WASAPI
from .jobs import Job
from .windows import NOWIN


def find_audio_device():
    """Ищет виртуальное устройство, которое отдаёт в dshow звук компьютера."""
    command = ["ffmpeg", "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"]
    result = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace",
                            creationflags=NOWIN)
    return AUDIO if AUDIO.lower() in result.stderr.lower() else None


class ProbeController:
    """Проверяет возможности FFmpeg и звука без блокировки окна."""

    def __init__(self, window):
        self.window = window

    def probe(self):
        self.window.probing = True
        self.window.status.setText(self.window.t("checking"))
        self.window.record_button.setEnabled(False)
        self.window.probe_job = Job(lambda: (encoders.available(), audio_capture.available(),
                                      find_audio_device()))
        self.window.probe_job.done.connect(self.apply_probe)
        self.window.probe_job.failed.connect(self.probe_failed)
        self.window.probe_job.start()

    def apply_probe(self, result):
        # сигнал Job может прийти после уничтожения виджетов окна
        if self.window.closing:
            return
        names, wasapi, dshow = result
        self.window.audio_sources = []
        if wasapi:
            self.window.audio_sources.append((self.window.t("audio_wasapi"), WASAPI))
        else:
            print("WASAPI loopback недоступен", file=sys.stderr)
        if dshow:
            self.window.audio_sources.append((self.window.t("audio_dshow"), DSHOW))
        else:
            print(f"Устройство {AUDIO} не найдено", file=sys.stderr)
        self.window.settings_ui.fill_audio_sources()
        self.window.probing = False
        self.window.settings_ui.fill_encoders(names)
        self.window.record_button.setEnabled(bool(names))
        self.window.show_idle_status()

    def probe_failed(self):
        if self.window.closing:
            return
        self.window.probing = False
        self.window.status.setText(self.window.t("check_failed"))
