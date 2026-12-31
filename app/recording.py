"""Запуск кусков FFmpeg, захват звука и склейка записей."""
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import audio_capture, encoders, video_clock
from .config import AUDIO, DSHOW, WASAPI, ZERO_COPY_RETRY
from .jobs import Job
from .windows import NOWIN


def concat_parts(folder, parts, output):
    """Склеивает куски записи без перекодирования. True, если файл записан."""
    listing = folder / "list.txt"
    listing.write_text("".join(f"file '{part.name}'\n" for part in parts), encoding="utf-8")
    command = ["ffmpeg", "-hide_banner", "-y", "-f", "concat", "-safe", "0",
               "-i", str(listing), "-c", "copy", str(output)]
    result = subprocess.run(command, capture_output=True, encoding="utf-8",
                            errors="replace", creationflags=NOWIN)
    if result.returncode == 0:
        return True
    output.unlink(missing_ok=True)
    with open(folder / "ffmpeg.log", "a", encoding="utf-8") as log:
        log.write("\n--- склейка кусков ---\n" + result.stderr[-2000:])
    return False


def save_recording(folder, parts, output, with_sound):
    """Пишет итоговый файл: звук вписывается в каждый кусок, куски склеиваются."""
    if with_sound:
        # у куска без WAV берём тишину: дорожки во всех кусках должны совпадать
        merged = []
        for part in parts:
            wav = part.with_suffix(".wav")
            sound = wav if wav.exists() and wav.stat().st_size > audio_capture.WAV_HEADER else None
            target = part.with_suffix(".sound.mkv")
            if audio_capture.mux_audio(part, sound, target) and target.stat().st_size:
                merged.append(target)
            else:
                target.unlink(missing_ok=True)
                merged.append(part)
        parts = merged
    return concat_parts(folder, parts, output)


class RecordingController:
    """Управляет кусками записи, паузой, остановкой и склейкой."""

    def __init__(self, window):
        self.window = window
        self.video_watch = None
        self.stop_job = None
        self.stopping = False
        self.after_stop = None
        self.finish_requested = False
        self.finish_problem = None

    def start_part(self):
        part = self.window.temp / f"part{len(self.window.parts):03}.mkv"
        dshow = self.window.recorded_audio and self.window.recorded_source == DSHOW
        wasapi = self.window.recorded_audio and self.window.recorded_source == WASAPI
        name = self.window.encoder.currentText()
        # масштаб на GPU умеет только QSV; если zero-copy уже не поднялся, второй раз
        # за запись не пробуем — обычный путь пишет то же самое, только через память
        zero_copy = self.window.zero_copy.isChecked() and not self.window.zero_copy_off
        if self.window.recorded_size and zero_copy and not encoders.scales_on_gpu(name, True):
            zero_copy, self.window.scaled_in_memory = False, True
        self.window.zero_copy_used = zero_copy
        # -progress нужен, чтобы узнать момент первого кадра видео: FFmpeg
        # открывается сотни миллисекунд, и звук, заякоренный на запуск, опаздывает
        command = ["ffmpeg", "-hide_banner", "-y"] + (["-progress", "pipe:1"] if wasapi else [])
        if wasapi:
            # звук пишется отдельным WAV-файлом; стартуем до FFmpeg, чтобы не потерять начало куска
            self.start_capture(part.with_suffix(".wav"))
        if dshow:
            command += ["-thread_queue_size", "1024", "-f", "dshow", "-i", f"audio={AUDIO}"]
        command += encoders.capture_args(name, self.window.fps.currentText(), zero_copy,
                                         self.window.recorded_size)
        command += encoders.video_args(name, encoders.quality_value(self.window.quality.value()))
        if dshow:
            command += ["-c:a", "aac", "-b:a", "160k"]
        command += [str(part)]
        # лог один на всю запись: по нему видно, почему упал любой из кусков
        with open(self.window.temp / "ffmpeg.log", "a", encoding="utf-8") as log:
            log.write(f"\n{time.strftime('%H:%M:%S')} {subprocess.list2cmdline(command)}\n")
            self.window.process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=log,
                                            stdout=subprocess.PIPE if wasapi else None,
                                            creationflags=NOWIN)
        self.video_watch = None
        if wasapi:
            # метку ставит единственный поток-читатель stdout
            self.video_watch = threading.Thread(
                target=video_clock.watch,
                args=(self.window.process.stdout, time.perf_counter(), self.on_video_start),
                daemon=True,
            )
            self.video_watch.start()
        self.window.parts.append(part)
        self.window.since = time.monotonic()

    def on_video_start(self, at, delay, clamped):
        """Вызывается потоком stdout FFmpeg при первом кадре; якорит звук в момент `at`.
        `clamped` означает, что оценка ушла раньше запуска процесса.
        """
        note = " (оценка ушла в прошлое, взято время запуска)" if clamped else ""
        print(f"Первый кадр видео: через {delay * 1000:.0f} мс после запуска FFmpeg{note}",
              file=sys.stderr)
        if self.window.audio_recorder is not None:
            self.window.audio_recorder.anchor(at)

    def start_capture(self, wav_path):
        """Запускает захват WASAPI для куска; при неудаче кусок пишем без звука."""
        try:
            if self.window.audio_recorder is None:
                self.window.audio_recorder = audio_capture.AudioRecorder()
            self.window.audio_recorder.start_part(wav_path)
        except Exception as error:
            print(f"Захват звука не получился, кусок пишем без звука: {error!r}", file=sys.stderr)
            self.close_recorder()

    def close_recorder(self):
        if self.window.audio_recorder is not None:
            self.window.audio_recorder.stop()
            self.window.audio_recorder = None

    @staticmethod
    def _stop_process(process):
        if process.stdin is not None:
            try:
                # q в stdin — штатная остановка: FFmpeg дописывает заголовки MKV
                process.stdin.write(b"q")
                process.stdin.flush()
            except (BrokenPipeError, OSError):
                # процесс мог завершиться до отправки q
                pass
            finally:
                try:
                    process.stdin.close()
                except (BrokenPipeError, OSError):
                    pass
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            # иначе окно будет ждать FFmpeg бесконечно
            process.kill()
            process.wait()

    def stop_part(self):
        """Просит FFmpeg дописать кусок и ждёт его выхода."""
        if self.window.process:
            self.window.elapsed += time.monotonic() - self.window.since
            self._stop_process(self.window.process)
            self.window.process = None
        if self.video_watch is not None:
            # watch единственный читает stdout и дочитывает pipe до EOF
            self.video_watch.join()
            self.video_watch = None
        if self.window.audio_recorder is not None:
            # захват останавливаем после FFmpeg: лишний хвост звука обрежет -shortest
            self.window.audio_recorder.stop_part()

    def _set_stop_buttons(self, stopping):
        self.window.record_button.setEnabled(not stopping)
        self.window.pause_button.setEnabled(not stopping)
        self.window.settings_button.setEnabled(not stopping and not self.window.recording)

    def _stop_work(self, close_recorder):
        self.stop_part()
        if close_recorder:
            self.close_recorder()

    def _begin_stop(self, callback=None, close_recorder=False):
        """Запускает блокирующую остановку в Job; callback придёт в GUI-поток."""
        self.after_stop = callback
        self.stopping = True
        self._set_stop_buttons(True)
        if (self.window.process is None and self.window.audio_recorder is None
                and self.video_watch is None):
            self._stop_done()
            return
        self.stop_job = Job(lambda: self._stop_work(close_recorder))
        self.stop_job.done.connect(self._stop_done)
        self.stop_job.failed.connect(self._stop_failed)
        self.stop_job.start()

    def _stop_done(self, _result=None):
        callback = self.after_stop
        self.after_stop = None
        self.stop_job = None
        if self.finish_requested:
            self._finish_after_stop()
            return
        self.stopping = False
        self._set_stop_buttons(False)
        if callback is not None:
            callback()

    def _finish_after_stop(self):
        if self.window.audio_recorder is not None:
            self.stopping = True
            self._set_stop_buttons(True)
            self.stop_job = Job(self.close_recorder)
            self.stop_job.done.connect(self._recorder_closed)
            self.stop_job.failed.connect(self._stop_failed)
            self.stop_job.start()
            return
        problem = self.finish_problem
        self.finish_requested = False
        self.finish_problem = None
        self.stopping = False
        self._set_stop_buttons(False)
        self._finish_stopped(problem)

    def _recorder_closed(self, _result=None):
        self.stop_job = None
        self._finish_after_stop()

    def _stop_failed(self):
        self.stop_job = None
        self.after_stop = None
        self.stopping = False
        self.finish_requested = False
        self.finish_problem = None
        self._set_stop_buttons(False)
        self.window.status.setText(self.window.t("problem_ffmpeg_died"))
        if self.window.closing:
            self.finish("problem_ffmpeg_died")

    def toggle(self):
        if self.window.saving or self.stopping:
            return
        if self.window.recording:
            self.finish()
        else:
            self.start_recording()

    def start_recording(self):
        if self.stopping:
            return
        if not self.window.encoder.currentText():
            return self.window.status.setText(self.window.t("no_encoder"))
        self.window.temp = Path(tempfile.mkdtemp(prefix="parts_", dir=self.window.folder))
        self.window.parts, self.window.elapsed, self.window.paused = [], 0.0, False
        # настройку звука фиксируем на всю запись: галка во время записи недействительна
        self.window.recorded_audio = self.window.audio_enabled()
        self.window.recorded_source = self.window.audio_source
        # разрешение тоже фиксируем на всю запись: куски после паузы пишут тот же кадр
        self.window.recorded_size = encoders.frame_size(self.window.screen_size(), self.window.video_height)
        self.window.zero_copy_off = self.window.scaled_in_memory = False
        self.start_part()
        self.window.recording = True
        self.window.record_button.setText(self.window.t("stop"))
        self.window.pause_button.setText("⏸")
        self.window.pause_button.show()
        self.window.timer_label.show()
        self.window.settings_button.setEnabled(False)
        self.window.status.setText(self.recording_status())

    def recording_status(self):
        """Статус идущей записи: с размером кадра, если он выбран, и с причиной zero-copy."""
        if not self.window.recorded_size:
            return self.window.t("recording_no_audio" if not self.window.audio_enabled() else "recording")
        text = self.window.t("recording_size_no_audio" if not self.window.audio_enabled() else "recording_size",
                      size=f"{self.window.recorded_size[0]}x{self.window.recorded_size[1]}")
        return text + (self.window.t("video_cpu_fallback") if self.window.scaled_in_memory else "")

    def toggle_pause(self):
        if self.stopping or not self.window.recording:
            return
        self.window.paused = not self.window.paused
        self.window.pause_button.setText("▶" if self.window.paused else "⏸")
        self.window.status.setText(self.window.t("paused") if self.window.paused else self.recording_status())
        self._begin_stop(self._pause_stopped)

    def _pause_stopped(self):
        if not self.window.paused:
            self.start_part()
            self.window.status.setText(self.recording_status())

    def finish(self, problem=None):
        """Останавливает запись; куски склеиваются в фоне."""
        if self.finish_requested and problem is None:
            return
        self.finish_requested = True
        if problem is not None or self.finish_problem is None:
            self.finish_problem = problem
        if not self.stopping:
            self._begin_stop(close_recorder=True)

    def _finish_stopped(self, problem):
        self.window.recording = False
        self.window.problem = problem
        self.window.record_button.setText(self.window.t("start"))
        self.window.pause_button.hide()
        self.window.timer_label.hide()
        self.window.settings_button.setEnabled(True)
        good = [p for p in self.window.parts if p.exists() and p.stat().st_size]
        if not good:
            shutil.rmtree(self.window.temp, ignore_errors=True)
            self.window.temp = None
            self.window.status.setText(self.window.t("empty"))
            if self.window.closing:
                self.window.close()
            return
        self.window.output = self.window.folder / time.strftime("%Y-%m-%d_%H-%M-%S.mkv")
        self.window.saving = True
        self.window.record_button.setEnabled(False)
        self.window.status.setText(self.window.t("saving"))
        folder, output = self.window.temp, self.window.output
        with_sound = self.window.recorded_audio and self.window.recorded_source == WASAPI
        self.window.save_job = Job(lambda: save_recording(folder, good, output, with_sound))
        self.window.save_job.done.connect(self.saved)
        self.window.save_job.failed.connect(lambda: self.saved(False))
        self.window.save_job.start()

    def saved(self, ok):
        """Показываем результат и завершаем запрошенное закрытие только при успехе."""
        self.window.saving = False
        self.window.record_button.setEnabled(bool(self.window.encoder.currentText()))
        if ok:
            shutil.rmtree(self.window.temp, ignore_errors=True)
            self.window.temp = None
            self.window.parts = []
            self.window.status.setText(self.window.t("saved_with_problem", problem=self.window.t(self.window.problem),
                                       name=self.window.output.name) if self.window.problem
                                else self.window.t("saved", name=self.window.output.name))
        else:
            self.window.status.setText(self.window.t("save_failed", folder=self.window.temp))
        if self.window.closing and ok:
            self.window.close()
        elif self.window.closing:
            # при ошибке оставляем окно и куски: путь в статусе нужен для восстановления
            self.window.closing = False

    def tick(self):
        if not self.window.recording or self.stopping:
            return
        if self.window.process and self.window.process.poll() is not None:
            if self.window.zero_copy_used and time.monotonic() - self.window.since < ZERO_COPY_RETRY:
                return self.retry_without_zero_copy()
            return self.finish("problem_ffmpeg_died")
        total = self.window.elapsed + (0 if self.window.paused else time.monotonic() - self.window.since)
        self.window.timer_label.setText(time.strftime("%H:%M:%S", time.gmtime(total)))
        self.window.timer_label.adjustSize()

    def retry_without_zero_copy(self):
        """Повторяет неудачный кусок через память и исключает неудачные секунды
        из таймера записи.
        """
        if self.stopping:
            return
        lost = time.monotonic() - self.window.since
        elapsed_before = self.window.elapsed
        self._begin_stop(lambda: self._retry_stopped(lost, elapsed_before))

    def _retry_stopped(self, lost, elapsed_before):
        added = self.window.elapsed - elapsed_before
        # stop_part уже добавил время куска; исключаем и время его остановки
        self.window.elapsed -= max(lost, added)
        self.window.zero_copy_off = True
        print("Zero-copy не запустился, запись идёт через память", file=sys.stderr)
        self.start_part()
        self.window.status.setText(self.window.t("video_zero_copy_failed"))
