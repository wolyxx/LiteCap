"""Определение момента первого видеокадра по выводу FFmpeg `-progress`.

Звук якорится на первый кадр, а не на запуск процесса: открытие FFmpeg занимает
несколько сотен миллисекунд.
"""
import time

PROGRESS_MEDIA = 0.1   # секунд видео, после которых оценка становится устойчивой
CATCH_UP = 0.02        # насколько оценки соседних строк должны сойтись
MAX_WAIT = 3.0         # дольше не ждём: метка нужна в самом начале куска


def watch(pipe, spawn, on_anchor):
    """Читает `-progress` до конца и вызывает `on_anchor` один раз.

    Минимум оценок компенсирует прогрев кодировщика; MAX_WAIT не даёт ждать бесконечно.
    Pipe нужно дочитывать: иначе FFmpeg заблокируется на переполненном буфере.
    """
    best, done = None, False

    def fire():
        nonlocal done
        done = True
        at = max(best, spawn)
        on_anchor(at, at - spawn, best < spawn)

    while True:
        line = pipe.readline()
        if not line:
            break
        if done:
            continue
        key, _, value = line.partition(b"=")
        if key not in (b"out_time_us", b"out_time_ms"):
            continue
        try:
            seconds = int(value) / 1_000_000
        except ValueError:
            continue                      # до первого кадра там N/A
        now = time.perf_counter()
        steady = best is not None and abs(now - seconds - best) <= CATCH_UP
        best = min(best, now - seconds) if best is not None else now - seconds
        if seconds >= PROGRESS_MEDIA and (steady or now - spawn > MAX_WAIT):
            fire()
    if best is not None and not done:
        fire()                            # процесс закончился раньше, чем догнали
