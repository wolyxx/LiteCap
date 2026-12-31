"""Виджет и контроллер предпросмотра экрана."""
import sys
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtMultimedia import QMediaCaptureSession, QScreenCapture, QVideoSink
from PySide6.QtWidgets import QApplication, QLabel

from . import cursor
from .config import PREVIEW_REPORT, PREVIEW_STAGES, PREVIEW_STATS, PREVIEW_WIDTH


class StageTime:
    """Считает среднее и максимум стадий показа кадра за интервал."""

    def __init__(self):
        self.total = self.worst = self.count = 0.0

    def note(self, seconds):
        ms = seconds * 1000
        self.total += ms
        self.count += 1
        self.worst = max(self.worst, ms)

    def take(self):
        """Строка «среднее/макс» и обнуление: следующий интервал с чистого листа."""
        if not self.count:
            return "нет"
        line = f"{self.total / self.count:.1f}/{self.worst:.1f}"
        self.__init__()
        return line


class Preview(QLabel):
    """Рисует QImage напрямую: `QPixmap.fromImage` на каждый кадр
    добавлял бы лишнюю копию буфера.
    """

    def __init__(self, on_paint=None, **kwargs):
        super().__init__(**kwargs)
        self.on_paint = on_paint      # статистика: сколько стоит отрисовка
        self.image = None
        self.pending = False        # кадр передан, но ещё не нарисован
        self.marked = 0.0

    def show_image(self, image):
        self.image = image
        self.pending = True
        self.marked = time.perf_counter()
        self.update()

    def clear_image(self):
        self.image = None
        self.pending = False
        self.update()

    def busy(self):
        """Пропускает кадр, если прошлый ещё не нарисован;
        иначе очередь кадров будет расти.
        """
        return self.pending and time.perf_counter() - self.marked < 0.1

    def paintEvent(self, event):
        super().paintEvent(event)      # фон со скруглением и надпись, когда картинки нет
        if self.image is None or self.image.isNull():
            return
        # Пропорция кадра от масштаба экрана не зависит, поэтому вписываем по ней:
        # размер на экране всегда один и тот же, меняется только число пикселей буфера.
        aspect = self.image.width() / self.image.height()
        if aspect * self.height() >= self.width():
            width, height = float(self.width()), self.width() / aspect
        else:
            width, height = self.height() * aspect, float(self.height())
        start = time.perf_counter()
        painter = QPainter(self)
        # отдельный шаг: буфер растягивается на область ближайшим пикселем — иначе
        # 480 неотличимо от 720; уменьшаем сглаженно, чтобы 1080 был резче 720
        painter.setRenderHint(QPainter.SmoothPixmapTransform,
                              self.image.width() > width * (self.devicePixelRatioF() or 1.0))
        painter.drawImage(QRectF((self.width() - width) / 2.0, (self.height() - height) / 2.0,
                                 width, height), self.image)
        painter.end()
        self.pending = False
        if self.on_paint is not None:
            self.on_paint(time.perf_counter() - start)


class PreviewController:
    """Управляет захватом экрана и отрисовкой кадров предпросмотра."""

    def __init__(self, window):
        self.window = window

    def init_capture(self):
        """Создаёт объекты Qt захвата и таймеры для текущего окна."""
        window = self.window
        window.capture_frames = 0
        window.capture_checked = False
        window.preview_sink = QVideoSink()
        window.preview_sink.videoFrameChanged.connect(self.show_frame)
        window.capture_session = QMediaCaptureSession(window)
        window.capture_session.setVideoSink(window.preview_sink)
        window.screen_capture = QScreenCapture(window)
        window.screen_capture.errorOccurred.connect(self.capture_lost)
        window.capture_session.setScreenCapture(window.screen_capture)
        window.preview_timer = QTimer(window, timeout=self.grab_preview)
        # Обычный таймер Windows квантуется ~15.6 мс: 60 FPS превращаются в 55.
        window.preview_timer.setTimerType(Qt.PreciseTimer)
        window.preview_report = QTimer(window, interval=PREVIEW_REPORT * 1000,
                                       timeout=self.report_preview_rate)

    def stop_capture(self):
        """Останавливает захват и таймеры, не трогая картинку и настройку."""
        self.window.screen_capture.stop()
        self.window.preview_timer.stop()
        self.window.preview_report.stop()

    def preview_rate(self):
        """Возвращает частоту предпросмотра: выбранную или частоту записи."""
        if self.window.preview_fps_auto.isChecked():
            return int(self.window.fps.currentText())
        return self.window.preview_fps_box.value()

    def set_preview_rate(self):
        """Qt применяет `maximumFrameRate` только при перезапуске захвата."""
        fps = self.preview_rate()
        if fps == self.window.preview_fps:
            return
        self.window.preview_fps = fps
        self.window.preview_timer.setInterval(1000 // fps)
        self.window.screen_capture.setMaximumFrameRate(fps)
        if self.window.screen_capture.isActive():
            self.window.screen_capture.stop()
            self.window.screen_capture.start()

    def start_preview(self):
        """Включает QScreenCapture или снимки экрана.
        Во время перетаскивания захват не запускается.
        """
        if not self.window.preview_enabled or self.window.dragging:
            return
        self.window.preview.setText("")
        self.set_preview_rate()
        self.window.preview_timer.start()
        self.window.preview_report.start()
        if not self.window.capture_checked or self.window.capture_frames:
            self.window.screen_capture.start()
            if not self.window.capture_checked:
                QTimer.singleShot(1500, self.check_capture)

    def stop_preview(self):
        """Полностью выключает захват экрана: и QScreenCapture, и снимки экрана."""
        self.stop_capture()
        self.window.preview.clear_image()
        self.show_disabled_preview()

    def show_disabled_preview(self):
        """Надпись вместо картинки, когда предпросмотр выключен кнопкой."""
        if self.window.preview_enabled:
            return
        self.window.preview.setText(self.window.t("preview_disabled"))
        self.move_timer_label()

    def preview_area(self):
        """Переводит размер виджета в физические пиксели через `devicePixelRatio`."""
        area = self.window.preview.size()
        ratio = self.screen_ratio()
        return max(1, round(area.width() * ratio)), max(1, round(area.height() * ratio))

    def screen_ratio(self):
        """Масштаб экрана Windows (devicePixelRatio); до показа окна может быть None."""
        screen = self.window.screen()
        return screen.devicePixelRatio() if screen is not None else 1.0

    def buffer_box(self):
        """Ширина буфера — выбранная настройка; высота следует пропорции кадра."""
        width = self.preview_width() or PREVIEW_WIDTH
        frame = self.preview_frame()
        return max(2, width), max(2, round(width * frame[1] / frame[0]))

    def preview_frame(self):
        """Пропорции для буфера: полученный кадр, а до первого кадра — область показа."""
        return self.window.frame_size or self.preview_area()

    def preview_width(self):
        """Разрешение предпросмотра из настроек: ширина буфера в физических пикселях."""
        return self.window.preview_size_box.currentData()

    def paint_frame(self, source):
        """Уменьшает кадр в переиспользуемый QImage и рисует курсор.
        Сглаживание включается только при уменьшении.
        """
        box = self.buffer_box()
        if self.window.canvas is None or (self.window.canvas.width(), self.window.canvas.height()) != box:
            self.window.canvas = QImage(box[0], box[1], QImage.Format_RGB32)
            frame = self.preview_frame()
            print(f"Предпросмотр: кадр {frame[0]}x{frame[1]} -> буфер {box[0]}x{box[1]} "
                  f"({self.preview_width()} px)", file=sys.stderr)
        painter = QPainter(self.window.canvas)
        # кадр уменьшаем сглаженно: без этого в буфер попадает каждая n-я строка,
        # и «высокое» разрешение предпросмотра ничем не отличалось бы от низкого
        painter.setRenderHint(QPainter.SmoothPixmapTransform, source.width() > box[0])
        if isinstance(source, QPixmap):
            painter.drawPixmap(self.window.canvas.rect(), source)
        else:
            painter.drawImage(self.window.canvas.rect(), source)
        painter.end()
        self.paint_cursor(self.window.canvas)
        return self.window.canvas

    def note(self, stage, start):
        """Замер стадии кадра; без LITECAP_PREVIEW_STATS функция ничего не делает."""
        if PREVIEW_STATS:
            self.window.stages[stage].note(time.perf_counter() - start)

    def note_paint(self, seconds):
        """Отклик виджета: время, проведённое в paintEvent."""
        self.window.stages["paint"].note(seconds)

    def show_frame(self, frame):
        """Кадр от QScreenCapture: показываем и отключаем снимки экрана."""
        start = time.perf_counter()
        image = frame.toImage()
        self.note("frame", start)
        self.window.preview_arrived += 1
        if image.isNull():
            return
        self.window.capture_frames += 1     # захват жив: по счётчику выбирают запасной путь
        if self.window.preview.busy():
            # поток интерфейса не справляется: этот кадр пропускаем, а не накапливаем
            self.window.preview_skipped += 1
            return
        self.window.preview_frames += 1
        self.window.preview_timer.stop()
        self.window.frame_size = (image.width(), image.height())
        start = time.perf_counter()
        canvas = self.paint_frame(image)
        self.note("scale", start)
        self.window.preview.show_image(canvas)
        self.move_timer_label()

    def grab_preview(self):
        """Запасной путь: снимок экрана через grabWindow."""
        if self.window.preview.busy():
            self.window.preview_skipped += 1
            return
        self.window.preview_frames += 1
        start = time.perf_counter()
        shot = QApplication.primaryScreen().grabWindow(0)
        self.note("frame", start)
        self.window.frame_size = (shot.width(), shot.height())
        start = time.perf_counter()
        canvas = self.paint_frame(shot)
        self.note("scale", start)
        self.window.preview.show_image(canvas)
        self.move_timer_label()

    def paint_cursor(self, canvas):
        """Рисует курсор в физический кадр: Windows не возвращает его
        вместе с QScreenCapture.
        """
        spot = cursor.state()
        if spot is None or not self.window.frame_size:
            return
        x, y, handle = spot
        image, hotspot = self.cursor_icon(handle)
        box = cursor.placement((x, y), hotspot, (image.width(), image.height()),
                               self.window.frame_size, (canvas.width(), canvas.height()))
        if box is None:
            return
        painter = QPainter(canvas)
        painter.drawImage(QRectF(*box), image, QRectF(0, 0, image.width(), image.height()))
        painter.end()

    def cursor_icon(self, handle):
        """Картинка курсора: обращаться к GDI на каждый кадр дорого, кэшируем."""
        icon = self.window.cursor_cache.get(handle)
        if icon is not None:
            return icon
        got = cursor.pixels(handle)
        if got is None:
            if not self.window.cursor_fallback:
                self.window.cursor_fallback = True
                print("Рисунок курсора из Windows не получен, рисуется своя стрелка",
                      file=sys.stderr)
            image, hotspot = self.arrow_cursor(), (0, 0)
        else:
            width, height, hotx, hoty, data = got
            # QImage буфер не удерживает: без copy данные умрут вместе с got
            image = QImage(data, width, height, width * 4, QImage.Format_ARGB32).copy()
            hotspot = (hotx, hoty)
        if len(self.window.cursor_cache) > 16:      # дескрипторы Windows переиспользуются
            self.window.cursor_cache.clear()
        icon = (image, hotspot)
        self.window.cursor_cache[handle] = icon
        return icon

    @staticmethod
    def arrow_cursor():
        """Запасной курсор: белая стрелка с чёрной обводкой, кончик в (1, 1)."""
        image = QImage(12, 19, QImage.Format_ARGB32_Premultiplied)
        image.fill(QColor(0, 0, 0, 0))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing)
        points = ((1, 1), (1, 15), (4.5, 12), (7, 18), (9.5, 17), (7, 11.5), (11, 11.5))
        pen = QPen(QColor(0, 0, 0))
        pen.setWidthF(1.2)                     # QPen(color, width) в PySide6 нет
        painter.setPen(pen)
        painter.setBrush(QColor(255, 255, 255))
        painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
        painter.end()
        return image

    def move_timer_label(self):
        self.window.timer_label.move(12, self.window.preview.height() - self.window.timer_label.height() - 12)

    def check_capture(self):
        """QScreenCapture не отдал ни одного кадра за 1.5 с — остаёмся на снимках."""
        self.window.capture_checked = True
        if not self.window.capture_frames:
            self.window.screen_capture.stop()
            print("QScreenCapture не отдаёт кадры, предпросмотр через grabWindow",
                  file=sys.stderr)

    def capture_lost(self, error, message):
        """Захват экрана сломался: возвращаемся к снимкам экрана."""
        self.window.capture_checked = True
        self.window.capture_frames = 0
        self.window.screen_capture.stop()
        print(f"QScreenCapture: {message}", file=sys.stderr)
        if not self.window.preview_enabled or self.window.dragging:
            return
        self.window.preview_timer.start()
        self.window.preview_report.start()

    def report_preview_rate(self):
        """Печатает фактическую частоту и источник кадров за интервал."""
        fps = self.window.preview_frames / PREVIEW_REPORT
        self.window.preview_frames = 0
        skipped, self.window.preview_skipped = self.window.preview_skipped, 0
        way = "QScreenCapture" if self.window.capture_frames else "grabWindow"
        frame = "x".join(str(value) for value in self.window.frame_size) or "нет"
        shown = f"{self.window.canvas.width()}x{self.window.canvas.height()}" if self.window.canvas else "нет"
        line = (f"Предпросмотр: {fps:.1f} FPS из {self.preview_rate()} ({way}, кадр {frame}, "
                f"буфер {shown}, пропуск {skipped})")
        if PREVIEW_STATS:
            arrived = self.window.preview_arrived / PREVIEW_REPORT
            self.window.preview_arrived = 0
            stages = ", ".join(f"{name} {self.window.stages[name].take()} мс" for name in PREVIEW_STAGES)
            line += f"\nСтадии: {stages}, вход {arrived:.1f} FPS"
        print(line, file=sys.stderr)

    def toggle_preview(self):
        """Кнопка предпросмотра: останавливает захват целиком, на запись не влияет."""
        self.window.preview_enabled = not self.window.preview_enabled
        self.window.settings_store.setValue("preview", self.window.preview_enabled)
        self.update_preview_button()
        if self.window.preview_enabled:
            self.start_preview()
        else:
            self.stop_preview()

    def update_preview_button(self):
        key = "preview_off" if self.window.preview_enabled else "preview_on"
        self.window.preview_button.setText(self.window.t(key))
