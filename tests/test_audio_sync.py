"""Проверка положения звука по времени захвата (`audio_capture.py`).

Запуск без FFmpeg, Qt и WASAPI: `pyaudiowpatch` заменён подставным потоком.

    python tests/test_audio_sync.py
"""
import array
import sys
import tempfile
import threading
import time
import types
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import _console  # noqa: E402

_console.enable()

RATE, CHANNELS, CHUNK = 48000, 2, 480          # 10 мс на кадр
LOUD = b"\x70\x2e" * CHANNELS                  # int16 11888 в обоих каналах

windows = []        # «играет» между этими отметками, сек от момента anchor()
mode = ["normal"]   # normal | dead | burst
T0 = [0.0]
opened = []

LOOPBACK = {"index": 10, "defaultSampleRate": float(RATE), "maxInputChannels": CHANNELS}
OUTPUT = {"index": 20, "defaultSampleRate": float(RATE), "maxOutputChannels": CHANNELS}


class FakeStream:
    """Отдавает кадры только в окнами звука: тишину захват пропускает."""

    def __init__(self, direction, callback):
        self.direction, self.callback = direction, callback
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while not self.stop.wait(0.01):
            if self.direction == "output":          # тихий поток вывода
                self.callback(None, CHUNK, {}, 0)
                continue
            if mode[0] == "dead":                   # устройство пропало
                continue
            for start, end in windows:
                if not (start <= time.perf_counter() - T0[0] < end):
                    continue
                data = LOUD * CHUNK
                self.callback(data, CHUNK, {}, 0)
                if mode[0] == "burst":              # кадры быстрее реального времени
                    self.callback(data, CHUNK, {}, 0)

    def close(self):
        self.stop.set()
        self.thread.join(timeout=2)


class FakePyAudio:
    def open(self, format=None, channels=None, rate=None, input=False, output=False,
             input_device_index=None, output_device_index=None, stream_callback=None):
        opened.append("input" if input else "output")
        return FakeStream("input" if input else "output", stream_callback)

    def get_default_wasapi_loopback(self):
        return LOOPBACK

    def get_default_wasapi_device(self, d_out=False, d_in=False):
        return OUTPUT

    def terminate(self):
        pass


module = types.ModuleType("pyaudiowpatch")
module.PyAudio = FakePyAudio
module.paInt16 = 1
module.paContinue = 0
sys.modules["pyaudiowpatch"] = module

from app import audio_capture  # noqa: E402

FAILS = []


def check(name, got, want, tolerance=0.0):
    ok = abs(got - want) <= tolerance if tolerance else got == want
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {got}"
          + ("" if ok else f" — ожидалось {want}±{tolerance}"))
    if not ok:
        FAILS.append(name)


def track(path, merge=2):
    """Длина дорожки и громкие отрезки в секундах: (секунды, [(начало, конец)]).

    merge — сколько блоков тишины по 10 мс всё ещё считаются тем же звуком. Подставной
    захват отдаёт кадры не ровно каждые 10 мс, а когда проснётся поток: на Windows
    гранулярность таймера 15,6 мс, поэтому между своими же кадрами он оставляет узкие
    щели, и без склейки один звук из 0,4 с распадался на два-три отрезка. Настоящая
    тишина в проверке — 1,1 с, её merge не склеивает.
    """
    with wave.open(str(path)) as reader:
        frames, rate = reader.getnframes(), reader.getframerate()
        data = array.array("h")
        data.frombytes(reader.readframes(frames))
    blocks = len(data) // (rate // 100 * CHANNELS)
    flags = []
    for i in range(blocks):
        chunk = data[i * RATE // 100 * CHANNELS:(i + 1) * RATE // 100 * CHANNELS]
        flags.append(bool(chunk) and max(max(chunk), -min(chunk)) > 3000)
    raw, start = [], None
    for i, loud in enumerate(flags):
        if loud and start is None:
            start = i
        elif not loud and start is not None:
            raw.append((start / 100, i / 100))
            start = None
    if start is not None:
        raw.append((start / 100, blocks / 100))
    segments = []
    for a, b in raw:                     # склеиваем отрезки через короткие щели
        if segments and a - segments[-1][1] <= merge / 100:
            segments[-1] = (segments[-1][0], b)
        else:
            segments.append((a, b))
    return frames / rate, segments


def record(folder, name, sound, seconds, state="normal"):
    """Кусок длительностью `seconds`: звук в окне `sound` (сек от старта видео)."""
    rec = audio_capture.AudioRecorder()
    windows[:] = [] if sound is None else [sound]
    mode[0] = state
    path = Path(folder) / f"{name}.wav"
    rec.start_part(path)
    rec.anchor()                       # тот момент, когда стартует FFmpeg
    T0[0] = time.perf_counter()
    time.sleep(seconds)
    rec.stop_part()
    length, segments = track(path)
    rec.stop()
    return rec, length, segments


folder = Path(tempfile.mkdtemp(prefix="litecap-sync-"))
print(f"файлы: {folder}")

print("\n-- 1) захват пропускает тишину --")
# В видео два звука: 0.30-0.70 и 1.80-2.20 с. Между ними 1.1 с тишины, которую
# подставной захват не отдал ни одним кадром.
rec_a = audio_capture.AudioRecorder()
windows[:] = [(0.3, 0.7), (1.8, 2.2)]
mode[0] = "normal"
path = folder / "gaps.wav"
rec_a.start_part(path)
rec_a.anchor()
T0[0] = time.perf_counter()
time.sleep(3.0)
rec_a.stop_part()
length, segments = track(path)
print("     отрезки звука: " + ", ".join(f"{a:.2f}-{b:.2f}" for a, b in segments))
check("звука ровно два", len(segments), 2)
if len(segments) == 2:
    check("первый звук на своём месте", segments[0][0] + segments[0][1], 1.00, 0.30)
    check("второй звук на своём месте", segments[1][0] + segments[1][1], 4.00, 0.30)
    check("пауза между звуками цела", segments[1][0] - segments[0][1], 1.10, 0.25)
check("длина дорожки равна времени куска", length, 3.00, 0.15)
check("на устройстве держится тихий поток", "output" in opened, True)
rec_a.stop()

print("\n-- 2) кадров нет совсем (устройство пропало) --")
rec, length, segments = record(folder, "silent", None, 1.5, state="dead")
check("тихая дорожка нужной длины", length, 1.50, 0.15)
check("звука не появилось", len(segments), 0)

print("\n-- 3) кадры приходят быстрее реального времени --")
rec, length, segments = record(folder, "burst", (0.2, 1.2), 1.5, state="burst")
check("дорожка не выросла вдвое", length, 1.50, 0.25)
if segments:
    check("звук начинается вовремя", segments[0][0], 0.20, 0.25)
check("лишние кадры отброшены", rec.overflow > 0, True)

print("\n-- 4) метка «первый кадр видео» указывает в прошлое --")
# Так работает litecap: FFmpeg запускается, первый его кадр происходит позже, и
# момент этого кадра восстанавливается по выводу FFmpeg — на несколько сотен
# миллисекунд НАЗАД от текущего времени. Звук, пришедший в этом окне, относится
# к началу видео и обязан сохраниться; всё, что было раньше метки, отрезается.
rec = audio_capture.AudioRecorder()
windows[:] = [(0.1, 0.5)]              # «в реальном времени»: тон с 0.1 по 0.5 с
mode[0] = "normal"
path = folder / "backdated.wav"
rec.start_part(path)
T0[0] = time.perf_counter()            # с этого момента считаем и окна звука
time.sleep(0.4)
rec.anchor(T0[0] + 0.2)                # первый кадр видео был через 0.2 с после старта
time.sleep(1.0)
rec.stop_part()
length, segments = track(path)
print("     отрезки звука: " + ", ".join(f"{a:.2f}-{b:.2f}" for a, b in segments))
check("тон из окна до метки не потерян", len(segments), 1)
if segments:
    check("тон начинается с нуля дорожки", segments[0][0], 0.0, 0.15)
    check("тон кончается на 0.3 с", segments[0][1], 0.30, 0.10)
check("в начале тишины нет", segments and segments[0][0] > 0.25, False)
check("звук до метки отброшен, а не растянут", round(rec.dropped / RATE, 1), 0.20, 0.10)
rec.stop()

print("\n-- 5) ручная поправка в миллисекундах --")
rec = audio_capture.AudioRecorder()
rec.set_offset(300)                    # звук позже на 0.3 с
windows[:] = [(0.6, 1.0)]
mode[0] = "normal"
path = folder / "late300.wav"
rec.start_part(path)
T0[0] = time.perf_counter()
rec.anchor(T0[0])
time.sleep(1.5)
rec.stop_part()
length, segments = track(path)
print("     +300 мс: " + ", ".join(f"{a:.2f}-{b:.2f}" for a, b in segments))
if segments:
    check("поправка сдвинула тон позже", segments[0][0], 0.90, 0.15)
check("дорожка выросла на поправку", length, 1.80, 0.20)
rec.stop()

rec = audio_capture.AudioRecorder()
rec.set_offset(-300)                   # звук раньше на 0.3 с
windows[:] = [(0.6, 1.0)]
mode[0] = "normal"
path = folder / "early300.wav"
rec.start_part(path)
T0[0] = time.perf_counter()
rec.anchor(T0[0])
time.sleep(1.5)
rec.stop_part()
length, segments = track(path)
print("     -300 мс: " + ", ".join(f"{a:.2f}-{b:.2f}" for a, b in segments))
if segments:
    check("отрицательная поправка сдвинула тон раньше", segments[0][0], 0.30, 0.15)
check("поправка не учитывается в отчёте", rec.shift_ms, -300)
rec.stop()

print("\n-- 6) контрольная: старый способ (кадры подряд) звук портит --")
original_write, original_pad = audio_capture.AudioRecorder._write, audio_capture.AudioRecorder._pad_to_now


def write_in_order(self, offset, data):
    self.writer.writeframes(data)
    self.written += len(data) // (self.channels * 2)


audio_capture.AudioRecorder._write = write_in_order
audio_capture.AudioRecorder._pad_to_now = lambda self: None
rec, length, segments = record(folder, "naive", (1.8, 2.2), 3.0)
audio_capture.AudioRecorder._write = original_write
audio_capture.AudioRecorder._pad_to_now = original_pad
print("     отрезки звука: " + ", ".join(f"{a:.2f}-{b:.2f}" for a, b in segments))
check("короткая дорожка — тест чувствителен к пропуску тишины", length < 1.0, True)
if segments:
    check("звук встал в начало вместо 1.8 с", segments[0][0] < 1.0, True)

print()
print("ИТОГ:", "все проверки пройдены" if not FAILS else f"провалено {len(FAILS)}: {FAILS}")
sys.exit(1 if FAILS else 0)
