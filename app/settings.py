"""Диалог настроек и сохранение их значений."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import encoders, strings
from .config import PREVIEW_FPS, PREVIEW_SIZES, PREVIEW_WIDTH, VERSION, VIDEO_NATIVE, VIDEO_SIZES


class Settings(QDialog):
    """Вкладки видео, предпросмотра и сведений о программе."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.store = window.settings_store
        self.setWindowTitle(window.t("settings"))
        self.setStyleSheet("QDialog { background: #3a3a3a; }")

        # Запись идёт с всего экрана, поэтому предпросмотр можно менять во время записи.
        self.tabs = QTabWidget()
        box = QVBoxLayout(self)
        box.addWidget(self.tabs)
        self.form, self.preview_form = QFormLayout(), QFormLayout()
        general, preview = QWidget(), QWidget()
        general.setLayout(self.form)
        preview.setLayout(self.preview_form)
        self.tabs.addTab(general, window.t("tab_general"))
        self.tabs.addTab(preview, window.t("tab_preview"))
        self.about_box = QVBoxLayout()
        about = QWidget()
        about.setLayout(self.about_box)
        self.tabs.addTab(about, window.t("tab_about"))

        self.fps = QComboBox()
        self.fps.addItems(["60", "30"])
        self.encoder = QComboBox()
        self.video_box = QComboBox()
        saved_video = int(self.store.value("video_height", VIDEO_NATIVE))
        window.video_height = saved_video if saved_video in VIDEO_SIZES else VIDEO_NATIVE
        self.fill_video_sizes()
        self.zero_copy = QCheckBox()
        self.quality = QSpinBox(minimum=1, maximum=10, value=5)
        self.quality_row = self.spin_row(self.quality)
        self.sound = QCheckBox(checked=True)
        self.load_general_settings()
        self.audio_box = QComboBox()
        self.audio_box.currentIndexChanged.connect(self.save_audio_source)
        self.preview_fps_auto = QCheckBox(window.t("preview_fps_auto"))
        auto = self.store.value("preview_fps_auto", True, bool)
        self.preview_fps_auto.setChecked(auto)
        self.preview_fps_box = QSpinBox(minimum=1, maximum=60, singleStep=5)
        window.preview_fps_value = int(self.store.value("preview_fps", PREVIEW_FPS))
        self.preview_fps_box.setValue(window.preview_fps_value)
        self.preview_size_box = QComboBox()
        saved = int(self.store.value("preview_width", PREVIEW_WIDTH))
        window.preview_size_value = saved if saved in PREVIEW_SIZES else PREVIEW_WIDTH
        self.fill_preview_sizes()
        self.folder_button = QPushButton(window.t("choose"))
        self.folder_button.clicked.connect(self.choose_folder)
        self.language_box = QComboBox()
        for code, title in strings.LANGUAGES.items():
            self.language_box.addItem(title, code)
        self.language_box.setCurrentIndex(self.language_box.findData(window.language))
        self.rows = []
        self.add_row(self.form, "encoder", self.encoder)
        self.add_row(self.form, "zero_copy", self.zero_copy)
        self.add_row(self.form, "fps", self.fps)
        self.add_row(self.form, "video_size", self.video_box)
        self.add_row(self.form, "quality", self.quality_row)
        self.add_row(self.form, "sound", self.sound)
        self.add_row(self.form, "audio_source", self.audio_box)
        self.add_row(self.form, "folder", self.folder_button)
        self.add_row(self.form, "language", self.language_box)
        self.add_row(self.preview_form, "preview_fps", self.preview_fps_field())
        self.add_row(self.preview_form, "preview_size", self.preview_size_box)

        self.about_copyright = QLabel(window.t("about_copyright"))
        self.about_license = QLabel(window.t("about_license"))
        self.about_version = QLabel(f"v{VERSION}")
        for label in (self.about_copyright, self.about_license, self.about_version):
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.about_box.addWidget(label)
        self.about_box.addStretch()

        self.language_box.currentIndexChanged.connect(self.change_language)
        self.video_box.currentIndexChanged.connect(self.save_video_size)
        self.encoder.currentIndexChanged.connect(self.save_encoder)
        self.fps.currentIndexChanged.connect(self.save_fps)
        self.zero_copy.toggled.connect(self.save_zero_copy)
        self.quality.valueChanged.connect(self.save_quality)
        self.sound.toggled.connect(self.save_sound)
        self.fps.currentIndexChanged.connect(window.preview_controller.set_preview_rate)
        self.fps.currentIndexChanged.connect(self.sync_preview_fps)
        self.preview_fps_auto.toggled.connect(self.sync_preview_fps)
        self.sync_preview_fps()
        self.preview_fps_box.valueChanged.connect(self.save_preview_settings)
        self.preview_size_box.currentIndexChanged.connect(self.save_preview_settings)
        self.preview_fps_auto.toggled.connect(self.save_preview_settings)

    def t(self, key, **fields):
        return self.window.t(key, **fields)

    def change_language(self):
        """Переключает язык интерфейса и запоминает выбор."""
        self.window.language = self.language_box.currentData()
        self.store.setValue("language", self.window.language)
        self.window.texts = strings.texts(self.window.language)
        self.window.retranslate()

    def retranslate(self):
        """Обновляет подписи диалога после смены языка."""
        self.setWindowTitle(self.t("settings"))
        self.folder_button.setText(self.t("choose"))
        self.tabs.setTabText(0, self.t("tab_general"))
        self.tabs.setTabText(1, self.t("tab_preview"))
        self.tabs.setTabText(2, self.t("tab_about"))
        self.about_copyright.setText(self.t("about_copyright"))
        self.about_license.setText(self.t("about_license"))
        self.preview_fps_auto.setText(self.t("preview_fps_auto"))
        self.fill_preview_sizes()
        self.fill_video_sizes()
        self.fill_audio_sources()
        for label, key in self.rows:
            label.setText(self.t(key))

    def video_sizes(self):
        """Возвращает доступные высоты записи для текущего экрана."""
        screen = self.window.screen_size()
        items = [(self.t("video_native"), VIDEO_NATIVE)]
        for height in VIDEO_SIZES:
            size = encoders.frame_size(screen, height)
            if size is None or screen is None or encoders.fits(screen, size):
                items.append((f"{height}p", height))
        return items

    def fill_video_sizes(self):
        """Заполняет список разрешений, сохраняя доступный выбор."""
        items = self.video_sizes()
        self.video_box.blockSignals(True)
        self.video_box.clear()
        for title, value in items:
            self.video_box.addItem(title, value)
        index = self.video_box.findData(self.window.video_height)
        if index < 0:
            index = self.video_box.findData(VIDEO_NATIVE)
        self.video_box.setCurrentIndex(max(0, index))
        self.video_box.blockSignals(False)

    def load_general_settings(self):
        """Восстанавливает общие настройки записи и каталог сохранения."""
        fps = str(self.store.value("fps", "60"))
        index = self.fps.findText(fps)
        self.fps.setCurrentIndex(index if index >= 0 else 0)
        self.zero_copy.setChecked(self.store.value("zero_copy", False, bool))
        self.quality.setValue(int(self.store.value("quality", 5)))
        self.sound.setChecked(self.store.value("sound", True, bool))
        folder = self.store.value("folder", "")
        if folder:
            self.window.folder = Path(folder)
            self.window.folder.mkdir(parents=True, exist_ok=True)

    def save_video_size(self):
        """Сохраняет разрешение для следующей записи."""
        self.window.video_height = self.video_box.currentData()
        self.store.setValue("video_height", self.window.video_height)

    def save_encoder(self):
        self.store.setValue("encoder", self.encoder.currentText())

    def save_fps(self):
        self.store.setValue("fps", self.fps.currentText())

    def save_zero_copy(self):
        self.store.setValue("zero_copy", self.zero_copy.isChecked())

    def save_quality(self):
        self.store.setValue("quality", self.quality.value())

    def save_sound(self):
        self.store.setValue("sound", self.sound.isChecked())

    def fill_encoders(self, names):
        """Заполняет кодировщики, сохраняя выбранный при доступном варианте."""
        saved = str(self.store.value("encoder", ""))
        self.encoder.blockSignals(True)
        self.encoder.clear()
        self.encoder.addItems(names)
        index = self.encoder.findText(saved) if saved else -1
        self.encoder.setCurrentIndex(index if index >= 0 else (0 if names else -1))
        self.encoder.blockSignals(False)

    def fill_audio_sources(self):
        """Заполняет список доступных способов записи звука."""
        keys = [key for _, key in self.window.audio_sources]
        saved = self.store.value("audio_source", "")
        self.audio_box.blockSignals(True)
        self.audio_box.clear()
        for title, key in self.window.audio_sources:
            self.audio_box.addItem(title, key)
        index = keys.index(saved) if saved in keys else 0
        self.audio_box.setCurrentIndex(index if keys else -1)
        self.audio_box.blockSignals(False)
        self.audio_box.setEnabled(bool(keys))
        self.window.audio_source = self.audio_box.currentData() if keys else None

    def add_row(self, form, key, field):
        """Добавляет строку с подписью в один из макетов диалога."""
        label = QLabel(self.t(key))
        form.addRow(label, field)
        self.rows.append((label, key))
        return label

    def preview_fps_field(self):
        """Создаёт счётчик частоты с галкой «как при записи»."""
        field = QWidget()
        row = QHBoxLayout(field)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(self.spin_row(self.preview_fps_box))
        row.addWidget(self.preview_fps_auto)
        return field

    def preview_sizes(self):
        """Возвращает варианты ширины буфера предпросмотра."""
        return [(f"{value} {self.t('px')}", value) for value in PREVIEW_SIZES]

    def fill_preview_sizes(self):
        """Заполняет варианты ширины буфера, сохраняя выбор."""
        self.preview_size_box.blockSignals(True)
        self.preview_size_box.clear()
        for title, value in self.preview_sizes():
            self.preview_size_box.addItem(title, value)
        index = self.preview_size_box.findData(self.window.preview_size_value)
        if index < 0:
            index = self.preview_size_box.findData(PREVIEW_WIDTH)
        self.preview_size_box.setCurrentIndex(max(0, index))
        self.preview_size_box.blockSignals(False)

    def sync_preview_fps(self):
        """Показывает частоту записи, пока включена галка «как при записи»."""
        auto = self.preview_fps_auto.isChecked()
        self.preview_fps_box.setEnabled(not auto)
        self.preview_fps_box.setValue(int(self.fps.currentText()) if auto
                                      else self.window.preview_fps_value)

    def save_preview_settings(self):
        """Сохраняет параметры предпросмотра и применяет частоту захвата."""
        auto = self.preview_fps_auto.isChecked()
        if not auto:
            self.window.preview_fps_value = self.preview_fps_box.value()
        self.store.setValue("preview_fps_auto", auto)
        self.store.setValue("preview_fps", self.window.preview_fps_value)
        self.window.preview_size_value = self.preview_size_box.currentData()
        self.store.setValue("preview_width", self.window.preview_size_value)
        self.sync_preview_fps()
        self.window.preview_controller.set_preview_rate()

    def save_audio_source(self):
        """Сохраняет выбранный способ записи звука."""
        self.window.audio_source = self.audio_box.currentData()
        self.store.setValue("audio_source", self.window.audio_source)
        self.window.show_idle_status()

    def choose_folder(self):
        """Выбирает каталог для записей без изменения других настроек."""
        path = QFileDialog.getExistingDirectory(self, self.t("folder_dialog"),
                                                str(self.window.folder))
        if path:
            self.window.folder = Path(path)
            self.store.setValue("folder", path)

    def spin_row(self, spin):
        """Создаёт счётчик со стрелками вместо стандартных кнопок QSpinBox."""
        spin.setButtonSymbols(QAbstractSpinBox.NoButtons)
        arrows = QVBoxLayout()
        arrows.setContentsMargins(0, 0, 0, 0)
        arrows.setSpacing(2)
        for text, step in (("▲", spin.stepUp), ("▼", spin.stepDown)):
            arrow = QPushButton(text, objectName="arrow")
            arrow.setFixedSize(24, 16)
            arrow.clicked.connect(step)
            arrows.addWidget(arrow)
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(spin)
        layout.addLayout(arrows)
        return row
