"""Фоновые задачи с результатом через Qt-сигналы."""
import sys
import threading

from PySide6.QtCore import QObject, Signal


class Job(QObject):
    """Работа в отдельном потоке: результат приходит сигналом в главный поток."""

    done = Signal(object)
    failed = Signal()

    def __init__(self, work):
        super().__init__()
        self.work = work

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            self.done.emit(self.work())
        except Exception as error:
            # иначе ошибка умрёт в потоке, и окно останется в ожидаемом состоянии
            print(f"Фоновая задача не выполнилась: {error!r}", file=sys.stderr)
            self.failed.emit()
