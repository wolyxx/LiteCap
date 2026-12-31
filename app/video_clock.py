# звук якорится на первый кадр: открытие FFmpeg занимает сотни миллисекунд
import time

PROGRESS_MEDIA = 0.1   # секунд видео, после которых оценка устойчива
CATCH_UP = 0.02        # насколько оценки соседних строк должны сойтись
MAX_WAIT = 3.0         # дольше не ждём: метка нужна в начале куска


def watch(pipe, spawn, on_anchor):
    """минимум оценок компенсирует прогрев; pipe дочитываем, иначе FFmpeg встанет."""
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
