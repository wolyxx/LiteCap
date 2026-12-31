"""Окно LiteCap: виджеты, состояние и работа с Windows."""
import sys
from pathlib import Path

import keyboard
from PySide6.QtCore import QEvent, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import encoders, resources, strings
from .config import APP_NAME, PREVIEW_STAGES, PREVIEW_STATS
from .preview import Preview, PreviewController, StageTime
from .probe import ProbeController
from .recording import RecordingController
from .settings import Settings
from .windows import (
    WM_ENTERSIZEMOVE,
    WM_EXITSIZEMOVE,
    event_type,
    message_id,
    set_blur,
)


class LiteCap(QWidget):
    hotkey = Signal()

    def __init__(self):
        super().__init__()
        self.hotkey_handle = None
        self.process = None
        self.recording = self.paused = False
        self.parts, self.elapsed, self.since = [], 0.0, 0.0
        self.temp = self.output = None
        self.audio_sources = []        # доступные способы звука: [(название, ключ)]
        self.recorded_size = None      # размер кадра этой записи, None — весь экран
        self.zero_copy_used = False    # zero-copy, с которым реально запустили FFmpeg
        self.zero_copy_off = False     # zero-copy отключён на всю запись
        self.scaled_in_memory = False  # выбранный масштаб потребовал память
        self.audio_source = None       # выбранный в настройках способ
        self.recorded_source = None    # способ этой записи
        self.audio_recorder = None     # AudioRecorder во время записи через WASAPI
        self.recorded_audio = False    # звук нужен был на этой записи
        self.saving = self.closing = self.probing = False
        self.problem = None
        self.settings_store = QSettings("LiteCap", "LiteCap")
        self.language = self.settings_store.value("language", strings.DEFAULT)
        self.texts = strings.texts(self.language)
        self.preview_enabled = self.settings_store.value("preview", True, bool)
        self.preview_frames = 0      # кадров предпросмотра ПОКАЗАНО за интервал замера
        self.preview_fps = 0         # последняя применённая частота захвата
        self.frame_size = ()         # размер полученного кадра, физические пиксели
        self.preview_skipped = 0     # кадров пропущено, пока прошлый не нарисован
        self.preview_arrived = 0     # кадров ОТДАНО захватом за интервал, для сравнения с показом
        self.stages = {name: StageTime() for name in PREVIEW_STAGES}
        self.canvas = None           # переиспользуемый буфер предпросмотра
        self.cursor_cache = {}       # картинки курсора по дескриптору GDI
        self.cursor_fallback = False # предупреждали ли про запасную стрелку
        self.hwnd = 0                # окно для SetWindowCompositionAttribute
        self.blur = True             # размытие включено (LITECAP_NO_BLUR=1 выключает)
        self.dragging = False        # окно двигают прямо сейчас
        self.drag_reported = False
        self.preview_controller = PreviewController(self)
        self.recording_controller = RecordingController(self)
        self.probe_controller = ProbeController(self)
        self.folder = Path.home() / "Videos" / "LiteCap"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.setWindowTitle(APP_NAME)
        if resources.APP_ICON is not None:
            self.setWindowIcon(resources.APP_ICON)      # frameless-окно: значок в панели задач
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resize(760, 540)

        root = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel(f"<b style='font-size:18px'>{APP_NAME}</b>"))
        top.addStretch()
        for text, action in (("—", self.showMinimized), ("✕", self.close)):
            top.addWidget(self.button(text, action))
        root.addLayout(top)

        self.preview = Preview(objectName="preview", alignment=Qt.AlignCenter,
                               on_paint=self.preview_controller.note_paint if PREVIEW_STATS else None)
        self.preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        root.addWidget(self.preview, 1)
        self.timer_label = QLabel("00:00:00", self.preview, objectName="timer")
        self.timer_label.hide()

        self.status = QLabel(self.t("ready"))
        root.addWidget(self.status)
        row = QHBoxLayout()
        row.addStretch()
        self.pause_button = self.button("⏸", self.recording_controller.toggle_pause)
        self.pause_button.hide()
        self.record_button = self.button(self.t("start"), self.recording_controller.toggle)
        self.record_button.setMinimumWidth(180)
        self.preview_button = self.button("", self.preview_controller.toggle_preview)
        self.preview_controller.update_preview_button()
        self.settings_button = self.button(self.t("settings"), self.open_settings)
        for widget in (self.pause_button, self.record_button, self.preview_button,
                       self.settings_button):
            row.addWidget(widget)
        row.addStretch()
        root.addLayout(row)

        self.settings_ui = Settings(self)
        self.settings = self.settings_ui
        self.tabs = self.settings_ui.tabs
        self.form = self.settings_ui.form
        self.preview_form = self.settings_ui.preview_form
        self.fps = self.settings_ui.fps
        self.encoder = self.settings_ui.encoder
        self.video_box = self.settings_ui.video_box
        self.zero_copy = self.settings_ui.zero_copy
        self.quality = self.settings_ui.quality
        self.quality_row = self.settings_ui.quality_row
        self.sound = self.settings_ui.sound
        self.audio_box = self.settings_ui.audio_box
        self.preview_fps_auto = self.settings_ui.preview_fps_auto
        self.preview_fps_box = self.settings_ui.preview_fps_box
        self.preview_size_box = self.settings_ui.preview_size_box
        self.folder_button = self.settings_ui.folder_button
        self.language_box = self.settings_ui.language_box
        self.about_box = self.settings_ui.about_box
        self.about_copyright = self.settings_ui.about_copyright
        self.about_license = self.settings_ui.about_license
        self.about_version = self.settings_ui.about_version
        self.rows = self.settings_ui.rows

        self.preview_controller.init_capture()
        self.preview_controller.start_preview()
        QTimer(self, interval=250, timeout=self.recording_controller.tick).start()
        self.hotkey.connect(self.recording_controller.toggle)
        self.hotkey_handle = keyboard.add_hotkey("f9", self.hotkey.emit)
        self.probe_controller.probe()

    def t(self, key, **fields):
        """Текст по ключу на текущем языке интерфейса."""
        return self.texts[key].format(**fields)

    def retranslate(self):
        """Обновляет подписи окна и статус после смены языка."""
        self.record_button.setText(self.t("stop") if self.recording else self.t("start"))
        self.settings_button.setText(self.t("settings"))
        self.settings_ui.retranslate()
        self.preview_controller.update_preview_button()
        self.preview_controller.show_disabled_preview()
        if self.recording and self.paused:
            self.status.setText(self.t("paused"))
        elif self.recording:
            self.status.setText(self.recording_controller.recording_status())
        elif self.saving:
            self.status.setText(self.t("saving"))
        else:
            self.show_idle_status()

    def audio_enabled(self):
        """Пишется ли звук рабочего стола с текущими настройками."""
        return self.sound.isChecked() and bool(self.audio_source)

    def screen_size(self):
        """Возвращает физический размер основного экрана."""
        screen = QApplication.primaryScreen()
        if screen is None:
            return None
        size, ratio = screen.geometry().size(), screen.devicePixelRatio()
        return encoders.physical_size((size.width(), size.height()), ratio)

    def button(self, text, action):
        widget = QPushButton(text)
        widget.clicked.connect(action)
        return widget

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QColor(255, 255, 255, 50))
        painter.setBrush(QColor(70, 70, 70, 60))
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 8, 8)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.windowHandle().startSystemMove()

    def nativeEvent(self, eventType, message):
        """Реакция на WM_ENTERSIZEMOVE/WM_EXITSIZEMOVE: на время перетаскивания
        предпросмотр и размытие выключаются, иначе окно идёт рывками.
        """
        if event_type(eventType) == "windows_generic_MSG":
            kind = message_id(message)
            if kind == WM_ENTERSIZEMOVE:
                self.begin_drag()
            elif kind == WM_EXITSIZEMOVE:
                self.end_drag()
        return super(LiteCap, self).nativeEvent(eventType, message)

    def begin_drag(self):
        """Начали двигать окно: захват экрана и размытие стоп, картинка остаётся."""
        if self.dragging:
            return
        self.dragging = True
        self.preview_controller.stop_capture()
        if self.blur:
            self.blur = False
            set_blur(self.hwnd, False)
        if not self.drag_reported:
            self.drag_reported = True
            print("Перетаскивание: захват предпросмотра и размытие выключены", file=sys.stderr)

    def end_drag(self):
        """Окно отпустили: возвращаем размытие и, если предпросмотр включён, захват."""
        if not self.dragging:
            return
        self.dragging = False
        if not self.blur:
            self.blur = True
            set_blur(self.hwnd, True)
        if self.preview_enabled and not self.isMinimized():
            self.preview_controller.start_preview()

    def changeEvent(self, event):
        if event.type() == QEvent.WindowStateChange:
            if self.isMinimized() or not self.preview_enabled:
                self.preview_controller.stop_preview()
            else:
                self.preview_controller.start_preview()
        super().changeEvent(event)

    def open_settings(self):
        self.settings.exec()

    def show_idle_status(self):
        """Статус, когда запись не идёт."""
        if self.probing:
            self.status.setText(self.t("checking"))
        elif not self.encoder.currentText():
            self.status.setText(self.t("no_encoder"))
        elif self.sound.isChecked() and not self.audio_source:
            self.status.setText(self.t("ready_no_audio"))
        else:
            self.status.setText(self.t("ready"))

    def unregister_hotkey(self):
        """Снимает F9, чтобы callback не обращался к закрытому окну."""
        if self.hotkey_handle is None:
            return
        try:
            keyboard.remove_hotkey(self.hotkey_handle)
        except Exception as error:
            # закрытие окна не должно зависеть от backend горячих клавиш
            print(f"Не удалось снять горячую клавишу F9: {error!r}", file=sys.stderr)
        self.hotkey_handle = None

    def closeEvent(self, event):
        self.closing = True
        if self.recording or self.saving:
            # сначала дописываем и склеиваем файл, закроемся из saved()
            event.ignore()
            if self.recording:
                self.recording_controller.finish()
            else:
                self.status.setText(self.t("saving_wait"))
            return
        self.unregister_hotkey()
        event.accept()
