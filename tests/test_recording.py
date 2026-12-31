"""Поведенческие проверки контроллера записи без FFmpeg и Qt.

    python tests/test_recording.py
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import _console

_console.enable()
from app import recording

FAILS = []


def check(name, got, want):
    ok = got == want
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {got}"
          + ("" if ok else f" — ожидалось {want}"))
    if not ok:
        FAILS.append(name)


class Value:
    def __init__(self, value):
        self._value = value

    def currentText(self):
        return self._value

    def value(self):
        return self._value


class Check:
    def __init__(self, value):
        self.value = value

    def isChecked(self):
        return self.value


class Widget:
    def __init__(self):
        self.calls = []

    def setText(self, text):
        self.calls.append(("text", text))

    def setEnabled(self, enabled):
        self.calls.append(("enabled", enabled))

    def show(self):
        self.calls.append(("show",))

    def hide(self):
        self.calls.append(("hide",))


class DeadProcess:
    stdout = None

    def poll(self):
        return 1

    def communicate(self, data, timeout=None):
        return None

    def kill(self):
        pass

    def wait(self):
        return None


class Input:
    def __init__(self):
        self.writes = []
        self.flushed = False
        self.closed = False

    def write(self, data):
        self.writes.append(data)

    def flush(self):
        self.flushed = True

    def close(self):
        self.closed = True


class StopProcess:
    def __init__(self, timeout=False):
        self.stdout = object()
        self.stdin = Input()
        self.timeout = timeout
        self.waits = []
        self.killed = False
        self.communicate_called = False

    def communicate(self, data, timeout=None):
        self.communicate_called = True
        raise AssertionError("communicate нельзя вызывать вместе с watch")

    def wait(self, timeout=None):
        self.waits.append(timeout)
        if self.timeout and not self.killed:
            raise recording.subprocess.TimeoutExpired("ffmpeg", timeout)
        return 0

    def kill(self):
        self.killed = True


class Watch:
    def __init__(self):
        self.joined = False

    def join(self):
        self.joined = True


class Audio:
    def __init__(self):
        self.stopped = False

    def stop_part(self):
        self.stopped = True

    def stop(self):
        self.stopped = True


class Signal:
    def connect(self, callback):
        self.callback = callback


class ImmediateJob:
    def __init__(self, work):
        self.work = work
        self.done = Signal()
        self.failed = Signal()

    def start(self):
        self.done.callback(self.work())


class ManualJob:
    instances = []

    def __init__(self, work):
        self.work = work
        self.done = Signal()
        self.failed = Signal()
        self.started = False
        self.instances.append(self)

    def start(self):
        self.started = True

    def succeed(self):
        self.done.callback(self.work())


class Window:
    def __init__(self, folder):
        self.folder = folder
        self.encoder = Value("CPU H.264")
        self.fps = Value("60")
        self.quality = Value(5)
        self.zero_copy = Check(False)
        self.status = Widget()
        self.record_button = Widget()
        self.pause_button = Widget()
        self.timer_label = Widget()
        self.settings_button = Widget()
        self.temp = None
        self.parts = []
        self.elapsed = 0.0
        self.since = 0.0
        self.paused = False
        self.recorded_audio = False
        self.recorded_source = None
        self.recorded_size = None
        self.zero_copy_off = False
        self.scaled_in_memory = False
        self.zero_copy_used = False
        self.process = None
        self.audio_recorder = None
        self.timer_label.adjustSize = lambda: None
        self.recording = False
        self.saving = False
        self.closing = False
        self.video_height = 720
        self.audio_source = None
        self.closed = False

    def t(self, key, **fields):
        return key

    def audio_enabled(self):
        return False

    def screen_size(self):
        return (1920, 1080)

    def close(self):
        self.closed = True


with tempfile.TemporaryDirectory(prefix="litecap-recording-") as folder:
    root = Path(folder)
    save_folder = root / "save"
    save_folder.mkdir()

    print("-- старт записи --")
    window = Window(save_folder)
    window.zero_copy_off = True
    window.scaled_in_memory = True
    controller = recording.RecordingController(window)
    started = []
    controller.start_part = lambda: started.append(True)
    controller.start_recording()
    check("размер фиксируется", window.recorded_size, (1280, 720))
    check("признаки zero-copy сброшены",
          (window.zero_copy_off, window.scaled_in_memory), (False, False))
    check("первый кусок запущен", started, [True])
    check("состояние записи", (window.recording, window.paused, window.elapsed),
          (True, False, 0.0))

    print("\n-- команда использует фиксированный размер --")
    window = Window(save_folder)
    window.temp = root / "parts"
    window.temp.mkdir()
    window.recorded_size = (1280, 720)
    window.video_height = 480             # при старте куска настройка уже не читается
    controller = recording.RecordingController(window)
    commands = []

    class Process:
        stdout = None

    def popen(command, **kwargs):
        commands.append(command)
        return Process()

    original_popen = recording.subprocess.Popen
    recording.subprocess.Popen = popen
    try:
        controller.start_part()
    finally:
        recording.subprocess.Popen = original_popen
    check("один кусок добавлен", len(window.parts), 1)
    check("команда использует фиксированный размер",
          any("scale=1280:720" in argument for argument in commands[0]), True)
    check("имя куска в команде", commands[0][-1], str(window.parts[0]))

    print("\n-- откат zero-copy --")
    window = Window(save_folder)
    window.temp = root / "retry-parts"
    window.temp.mkdir()
    window.recorded_size = (1280, 720)
    window.zero_copy_used = True
    window.process = DeadProcess()
    window.recording = True
    controller = recording.RecordingController(window)
    controller.stop_part = lambda: None
    restarted = []
    controller.start_part = lambda: restarted.append(True)
    now = [100.0]
    original_monotonic = recording.time.monotonic
    original_job = recording.Job
    recording.time.monotonic = lambda: now[0]
    recording.Job = ImmediateJob
    try:
        window.since = 98.0
        window.elapsed = 4.0
        controller.retry_without_zero_copy()
        check("откат записан через память", window.zero_copy_off, True)
        check("неудачное время вычтено из elapsed", window.elapsed, 2.0)
        check("новый кусок запущен", restarted, [True])

        window.process = DeadProcess()
        window.zero_copy_used = True
        window.since = 98.0
        window.elapsed = 4.0
        recording.time.monotonic = lambda: 112.0
        finished = []
        controller.finish = lambda problem=None: finished.append(problem)
        controller.tick()
        check("после истечения срока отката записи нет",
              finished, ["problem_ffmpeg_died"])
    finally:
        recording.time.monotonic = original_monotonic
        recording.Job = original_job

    print("\n-- неудачное время остановки zero-copy --")
    window = Window(save_folder)
    window.process = DeadProcess()
    window.recording = True
    window.since = 100.0
    window.elapsed = 4.0
    controller = recording.RecordingController(window)
    clock = iter([101.2, 101.5])
    original_monotonic = recording.time.monotonic
    original_job = recording.Job
    recording.time.monotonic = lambda: next(clock)
    recording.Job = ImmediateJob

    def stop_part():
        window.elapsed += recording.time.monotonic() - window.since

    controller.stop_part = stop_part
    controller.start_part = lambda: None
    try:
        controller.retry_without_zero_copy()
        check("время неудачного куска исключено", window.elapsed, 4.0)
    finally:
        recording.time.monotonic = original_monotonic
        recording.Job = original_job

    print("\n-- таймер исключает паузу --")
    window = Window(save_folder)
    window.recording = True
    window.paused = True
    window.elapsed = 12.5
    window.since = 100.0
    recording.time.monotonic = lambda: 120.0
    controller = recording.RecordingController(window)
    try:
        controller.tick()
        check("таймер во время паузы", window.timer_label.calls[-1], ("text", "00:00:12"))
    finally:
        recording.time.monotonic = original_monotonic

    print("\n-- остановка с потоком stdout --")
    window = Window(save_folder)
    process = StopProcess()
    watch = Watch()
    audio = Audio()
    window.process = process
    window.audio_recorder = audio
    window.since = 90.0
    controller = recording.RecordingController(window)
    controller.video_watch = watch
    original_monotonic = recording.time.monotonic
    recording.time.monotonic = lambda: 100.0
    try:
        controller.stop_part()
    finally:
        recording.time.monotonic = original_monotonic
    check("communicate не вызывается", process.communicate_called, False)
    check("q отправлен в stdin", process.stdin.writes, [b"q"])
    check("stdin закрыт", process.stdin.closed, True)
    check("ожидание процесса", process.waits, [10])
    check("поток stdout дождался EOF", watch.joined, True)
    check("ссылка на процесс очищена", window.process, None)
    check("звук остановлен после видео", audio.stopped, True)

    print("\n-- таймаут остановки --")
    window = Window(save_folder)
    process = StopProcess(timeout=True)
    watch = Watch()
    window.process = process
    controller = recording.RecordingController(window)
    controller.video_watch = watch
    controller.stop_part()
    check("процесс убит после таймаута", process.killed, True)
    check("после kill выполнено wait", process.waits, [10, None])
    check("поток stdout закрыт после kill", watch.joined, True)

    print("\n-- асинхронная остановка --")
    window = Window(save_folder)
    window.temp = root / "finish-parts"
    window.temp.mkdir()
    process = StopProcess()
    window.process = process
    window.recording = True
    controller = recording.RecordingController(window)
    ManualJob.instances = []
    original_job = recording.Job
    recording.Job = ManualJob
    try:
        controller.finish()
        job = ManualJob.instances[-1]
        check("фоновая остановка запущена", job.started, True)
        check("интерфейс отмечен остановкой", controller.stopping, True)
        check("работа не выполнена до сигнала", window.process, process)
        check("запись не завершена до сигнала", window.recording, True)
        job.succeed()
        check("процесс остановлен после сигнала", window.process, None)
        check("запись завершена после сигнала", window.recording, False)
        check("статус пустой записи", window.status.calls[-1], ("text", "empty"))
    finally:
        recording.Job = original_job

    print("\n-- пауза не ждёт в GUI --")
    window = Window(save_folder)
    window.recording = True
    window.process = StopProcess()
    controller = recording.RecordingController(window)
    started = []
    controller.start_part = lambda: started.append(True)
    ManualJob.instances = []
    recording.Job = ManualJob
    try:
        controller.toggle_pause()
        job = ManualJob.instances[-1]
        check("пауза запущена асинхронно", controller.stopping, True)
        check("новый кусок ещё не запущен", started, [])
        job.succeed()
        check("пауза применена после сигнала", window.paused, True)
        check("остановка снята после сигнала", controller.stopping, False)
        check("при паузе кусок не перезапускается", started, [])
    finally:
        recording.Job = original_job

    print("\n-- закрытие во время паузы --")
    window = Window(save_folder)
    window.temp = root / "close-pause-parts"
    window.temp.mkdir()
    window.recording = True
    window.process = StopProcess()
    audio = Audio()
    window.audio_recorder = audio
    controller = recording.RecordingController(window)
    ManualJob.instances = []
    recording.Job = ManualJob
    try:
        controller.toggle_pause()
        first_job = ManualJob.instances[-1]
        window.closing = True
        controller.finish()
        first_job.succeed()
        check("звук закрывается отдельной задачей", len(ManualJob.instances), 2)
        check("финализация ждёт закрытия звука", window.recording, True)
        ManualJob.instances[-1].succeed()
        check("звук освобождён", window.audio_recorder, None)
        check("запись завершена", window.recording, False)
        check("окно закрыто после финализации", window.closed, True)
    finally:
        recording.Job = original_job

    print("\n-- неудачная склейка при закрытии --")
    window = Window(save_folder)
    parts_folder = root / "failed-parts"
    parts_folder.mkdir()
    window.temp = parts_folder
    window.closing = True
    window.saving = True
    window.t = lambda key, **fields: f"{key}:{fields.get('folder', '')}"
    controller = recording.RecordingController(window)
    controller.saved(False)
    check("окно остаётся открытым", window.closed, False)
    check("повторное закрытие доступно", window.closing, False)
    check("куски не удалены", window.temp, parts_folder)
    check("в статусе виден каталог", window.status.calls[-1],
          ("text", f"save_failed:{parts_folder}"))

    print("\n-- успешная склейка при закрытии --")
    window = Window(save_folder)
    window.temp = root / "saved-parts"
    window.temp.mkdir()
    window.output = root / "recording.mkv"
    window.problem = None
    window.closing = True
    window.saving = True
    controller = recording.RecordingController(window)
    controller.saved(True)
    check("успешная склейка закрывает окно", window.closed, True)
    check("куски удалены после успеха", window.temp, None)

print()
print("ИТОГ:", "проверки записи пройдены" if not FAILS else f"провалено {len(FAILS)}: {FAILS}")
sys.exit(1 if FAILS else 0)
