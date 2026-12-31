"""Проверка восстановления момента первого видеокадра (`video_clock.py`).

Подставной источник воспроизводит `-progress pipe:1`; настоящий FFmpeg не обязателен.

    python tests/test_video_anchor.py
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import _console  # noqa: E402

_console.enable()
from app import video_clock  # noqa: E402

FAILS = []

# Допуск: и источник, и часы в этом файле подставные, реального сна нет — остаётся
# только округление out_time до микросекунд (int() отбрасывает остаток).
EXACT = 1e-4


def check(name, got, want, tolerance=None):
    ok = abs(got - want) <= tolerance if tolerance is not None else got == want
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {got}"
          + ("" if ok else f" — ожидалось {want}"
             + (f"±{tolerance}" if tolerance is not None else "")))
    if not ok:
        FAILS.append(name)


class FakeClock:
    """Подставной `time`: часы модуля идут по расписанию источника, реального сна нет.

    app.video_clock берёт время через time.perf_counter(). Раньше тест спал по-настоящему,
    и на загруженной машине планировщик будил поток позже графика на десятки
    миллисекунд — проверка падала без всякой вины модуля. Здесь остаётся арифметика
    метки, и она детерминирована.
    """

    def __init__(self):
        self.now = 0.0

    def perf_counter(self):
        return self.now


class FakePipe:
    """Печатает строки `-progress` по расписанию: [(секунды от запуска, media)].

    media — это out_time, который FFmpeg сообщает в момент строки; None означает
    `out_time_us=N/A`, что бывает до первого кадра. single=True печатает только
    out_time_us — так задают источник, где оценки соседних строк не сходятся.
    """

    def __init__(self, blocks, clock, single=False):
        self.clock = clock
        self.lines = []
        for wall, media in blocks:
            text = b"out_time_us=N/A\n" if media is None else b"out_time_us=%d\n" % int(
                media * 1_000_000)
            self.lines.append((wall, text))
            if not single:
                self.lines.append((wall, b"out_time_ms=%d\n" % int((media or 0) * 1_000_000)))
            self.lines.append((wall, b"dup_frames=0\n"))
            self.lines.append((wall, b"progress=continue\n"))
        self.i = 0

    def readline(self):
        if self.i >= len(self.lines):
            return b""
        wall, line = self.lines[self.i]
        self.i += 1
        self.clock.now = wall          # строка вышла ровно в этот момент
        return line


def recover(blocks, single=False):
    """Метрики подставного источника: [(момент кадра, задержка, спешил ли, когда вышел)]."""
    got = []
    clock = FakeClock()
    real_time = video_clock.time
    video_clock.time = clock
    try:
        video_clock.watch(FakePipe(blocks, clock, single), 0.0,
                          lambda at, delay, clamped: got.append((at, delay, clamped,
                                                                 clock.now)))
    finally:
        video_clock.time = real_time
    return got


print("-- 1) живой источник, FFmpeg открывается с задержкой --")
# Первый кадр видео — через 0.35 с после запуска процесса; к моменту каждой строки
# видео покрыло ровно (wall - 0.35) секунд.
t0 = 0.35
got = recover([(w, w - t0) for w in (0.5, 1.0, 1.5, 2.0)])
check("метрика получена одна", len(got), 1)
at, delay, clamped, fired = got[0]
print(f"     оценка задержки старта: {delay * 1000:.0f} мс, истина {t0 * 1000:.0f} мс")
check("задержка восстановлена", delay, t0, EXACT)
check("прошлым это не сочтено", clamped, False)

print("\n-- 2) прогрев кодировщика: первые строки отстают --")
# Два первых dump'а сообщают меньше видео, чем прошло времени. Наивная оценка по
# первой строке ушла бы на 0.2 с вперёд; минимум по строкам этого не делает.
t0 = 0.4
got = recover([(0.5, 0.0), (1.0, 0.3), (1.5, 1.1), (2.0, 1.6)])
at, delay, clamped, fired = got[0]
print(f"     оценка задержки старта: {delay * 1000:.0f} мс, истина {t0 * 1000:.0f} мс")
check("минимум по строкам близок к истине", delay, t0, EXACT)

print("\n-- 3) источник спешит: оценка уходит раньше запуска процесса --")
# Так читается файл быстрее реального времени. Кадр раньше запуска FFmpeg быть не
# мог, поэтому метка = момент запуска, и это отдельно сообщается: метка неверна.
got = recover([(0.5, 0.9), (1.0, 1.5)])
check("метрика получена", len(got), 1)
at, delay, clamped, fired = got[0]
check("задержка неотрицательная", delay >= 0, True)
check("сообщено, что оценка ушла в прошлое", clamped, True)

print("\n-- 4) мусор в выводе не сбивает --")
got = recover([(0.3, None), (0.9, 0.6)])      # N/A до первого кадра
check("N/A проигнорирован, метка из второй строки", len(got), 1)
if got:
    print(f"     оценка задержки старта: {got[0][1] * 1000:.0f} мс (истина 300)")
    check("задержка старта восстановлена", got[0][1], 0.3, EXACT)

print("\n-- 5) строки не сходятся: метка выходит по MAX_WAIT, а не в конце файла --")
# Отставание кодировщика растёт от строки к строке, поэтому соседние оценки не сходятся и
# устойчивости не дождаться. Метка всё равно должна появиться сама — через MAX_WAIT.
got = recover([(0.5, 0.2), (1.0, 0.6), (1.5, 1.0), (2.0, 1.4), (2.5, 1.8), (3.5, 2.8)],
              single=True)
check("метрика получена без сходимости", len(got), 1)
at, delay, clamped, fired = got[0]
print(f"     метка вышла на {fired:.1f} с, задержка {delay * 1000:.0f} мс (истина 300)")
check("ждал MAX_WAIT, а не конец файла", fired, 3.5, EXACT)
check("взята лучшая из оценок", delay, 0.3, EXACT)
check("источник не спешил", clamped, False)

print("\n-- 6) вывод настоящего FFmpeg разбирается и дочитывается до конца --")
import os
import shutil
import subprocess

os.environ["PATH"] = "/tmp/bin" + os.pathsep + os.environ["PATH"]
if not shutil.which("ffmpeg"):
    print("     ffmpeg не найден — проверка пропущена")
else:
    spawn = time.perf_counter()
    proc = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                             "-f", "lavfi", "-i", "testsrc=size=320x240:rate=60",
                             "-c:v", "libx264", "-preset", "ultrafast", "-t", "0.5",
                             "-progress", "pipe:1", "-f", "null", "-"],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    got = []
    video_clock.watch(proc.stdout, spawn, lambda *a: got.append(a))
    rest = proc.stdout.read()          # watch обязан дочитать pipe: иначе FFmpeg встанет
    # 60 секунд: на загруженной машине 0.5 с материала кодируются дольше, а висящий
    # недочитанный pipe всё равно упрётся именно в этот таймаут.
    proc.wait(timeout=60)
    print(f"     метка: {'есть' if got else 'нет'}, непрочитанных байт в pipe: {len(rest)}")
    check("pipe дочитан до конца", rest, b"")
    check("метрика есть", len(got) >= 1, True)
    if got:
        at, delay, clamped = got[0]
        print(f"     оценка задержки старта: {delay * 1000:.0f} мс, clamped={clamped}")
        check("задержка неотрицательная", delay >= 0, True)
        check("задержка правдоподобная", delay < 5.0, True)
        # файл читается быстрее реального времени — оценка должна быть клампнута
        check("спешащий источник помечен", clamped, True)

print()
print("ИТОГ:", "все проверки пройдены" if not FAILS else f"провалено {len(FAILS)}: {FAILS}")
sys.exit(1 if FAILS else 0)
