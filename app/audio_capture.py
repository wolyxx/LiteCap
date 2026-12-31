"""Захват звука WASAPI и добавление его к кускам видео.

Кадры ставятся по времени захвата, а не подряд: callback пропускает тишину. Тихий поток
держит устройство активным, а якорь — первый видеокадр, поэтому задержка запуска FFmpeg
не сдвигает звук. Импорт pyaudiowpatch отложен: библиотека нужна только в Windows.
"""
import queue
import subprocess
import sys
import threading
import time
import wave

try:
    NO_WINDOW = subprocess.CREATE_NO_WINDOW
except AttributeError:
    NO_WINDOW = 0

SILENCE = "anullsrc=channel_layout=stereo:sample_rate=48000"
WAV_HEADER = 44  # пустой WAV: заголовок без данных
ZERO = b"\x00"
AHEAD_SECONDS = 0.05   # на столько дорожка может опережать часы: запас на стартовый буфер
PRE_ANCHOR_BLOCKS = 128  # сколько блоков звука копить до момента первого кадра видео


def available():
    """True, если PyAudioWPatch установлен и есть loopback для колонок по умолчанию."""
    try:
        import pyaudiowpatch as pyaudio
        pa = pyaudio.PyAudio()
        try:
            pa.get_default_wasapi_loopback()
            return True
        finally:
            pa.terminate()
    except Exception:
        # PyAudioWPatch может не быть (Linux) или не найден WASAPI: фоновую проверку не роняем
        return False


def mux_audio(video_path, wav_path, output_path):
    """Вставляет WAV в кусок: видео копируется, звук кодируется в AAC 48 кГц.
    `apad` и `-shortest` выравнивают дорожки между кусками.
    """
    audio = ["-i", str(wav_path)] if wav_path else ["-f", "lavfi", "-i", SILENCE]
    command = ["ffmpeg", "-hide_banner", "-y", "-i", str(video_path), *audio,
               "-map", "0:v", "-map", "1:a", "-af", "apad",
               "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
               "-shortest", str(output_path)]
    result = subprocess.run(command, capture_output=True, encoding="utf-8",
                            errors="replace", creationflags=NO_WINDOW)
    return result.returncode == 0


class AudioRecorder:
    """Пишет звук в отдельный WAV на каждый кусок.
    Callback, `_drain` и поток записи синхронизированы блокировкой.
    """

    def __init__(self):
        import pyaudiowpatch as pyaudio
        self.pyaudio = pyaudio
        self.pa = pyaudio.PyAudio()
        self.lock = threading.Lock()
        self.queue = queue.Queue()
        self.writer = None      # открытый WAV текущего куска
        self.stream = None      # loopback-захват
        self.silence = None     # тихий поток, держит устройство вывода активным
        self.device_index = None
        self.output_index = None
        self.rate = 0
        self.channels = 0
        self.output_rate = 0
        self.output_channels = 0
        self.stopped = False
        self.zero = None        # время первого кадра видео: от него считается позиция
        self.shift_ms = 0       # ручная поправка звука, мс (положительная = позже)
        self.shift = 0          # она же, в кадрах частоты устройства
        self.written = 0        # кадров в WAV, с учётом вставленной тишины
        self.pad = 0            # кадров тишины на месте пропусков
        self.dropped = 0        # кадров, пришедших до старта видео
        self.overflow = 0       # кадров, которые встали бы позже текущего момента
        self.frames = 0         # сколько кадров отдал PortAudio, для отчёта ниже
        self.gap = 0.0          # самый большой перерыв между вызовами, сек
        self.last = 0.0
        self.started = 0.0
        self.thread = threading.Thread(target=self._drain, daemon=True)
        self.thread.start()

    def start_part(self, wav_path):
        """Открывает захват и WAV для нового куска; позиции считаются от anchor()."""
        loopback = self.pa.get_default_wasapi_loopback()
        output = self.pa.get_default_wasapi_device(d_out=True)
        with self.lock:
            self.device_index = loopback["index"]
            self.output_index = output["index"]
            self.rate = int(loopback["defaultSampleRate"])
            self.channels = loopback["maxInputChannels"]
            self.output_rate = int(output["defaultSampleRate"])
            self.output_channels = output["maxOutputChannels"]
            self.started = time.perf_counter()
            self.frames, self.gap, self.last = 0, 0.0, self.started
            self.zero, self.written = None, 0
            self.pad, self.dropped, self.overflow = 0, 0, 0
            self.shift = int(self.shift_ms / 1000 * self.rate)
            if self.output_rate != self.rate:
                print(f"Частоты loopback ({self.rate} Гц) и устройства вывода "
                      f"({self.output_rate} Гц) различаются", file=sys.stderr)
            self.writer = wave.open(str(wav_path), "wb")
            self.writer.setnchannels(self.channels)
            self.writer.setsampwidth(2)
            self.writer.setframerate(self.rate)
            self._open_streams()

    def stop_part(self):
        """Закрывает захват и WAV текущего куска."""
        with self.lock:
            # захват закрываем раньше тишины: устройство остаётся активным,
            # пока захват не отдал последние кадры
            self._close_stream(self.stream)
            self.stream = None
            self._close_stream(self.silence)
            self.silence = None
            if self.writer is None:
                return
            if self.zero is None:
                self.anchor()   # метку так и не получили: считаем началом текущий момент
            self.gap = max(self.gap, time.perf_counter() - self.last)
            # долить кадры, которые ещё не успели попасть в WAV
            while True:
                try:
                    item = self.queue.get_nowait()
                except queue.Empty:
                    break
                if item is None:
                    break
                self._write(*item)
            self._pad_to_now()
            self.close_writer()
            self._report()

    def set_offset(self, ms):
        """Ручная поправка звука в мс: положительная — позже, отрицательная — раньше."""
        self.shift_ms = int(ms)
        if self.rate:
            self.shift = int(self.shift_ms / 1000 * self.rate)

    def anchor(self, at=None):
        """Якорь — первый видеокадр, а не запуск FFmpeg; до него кадры ждут в очереди.
        `perf_counter()` не зависит от настроек системных часов.
        """
        with self.lock:
            if self.stopped or self.zero is not None:
                return          # якорь ставится один раз на кусок
            self.zero = at if at is not None else time.perf_counter()
            self.written = 0
            self.last = time.perf_counter()

    def stop(self):
        """Останавливает запись и освобождает PortAudio."""
        self.stop_part()
        self.stopped = True
        self.queue.put(None)
        self.thread.join(timeout=2)
        try:
            self.pa.terminate()
        except Exception:
            pass

    def _open_streams(self):
        """Тихий поток вывода и loopback-захват с него; вызывается под блокировкой."""
        self._close_streams()
        self._open_silence()
        self.stream = self.pa.open(format=self.pyaudio.paInt16,
                                   channels=self.channels,
                                   rate=self.rate,
                                   input=True,
                                   input_device_index=self.device_index,
                                   stream_callback=self._callback)

    def _open_silence(self):
        if not self.output_channels:
            return
        try:
            self.silence = self.pa.open(format=self.pyaudio.paInt16,
                                        channels=self.output_channels,
                                        rate=self.output_rate,
                                        output=True,
                                        output_device_index=self.output_index,
                                        stream_callback=self._silence)
        except Exception as error:
            # устройство занято эксклюзивным потоком: пишем без удержания, кадры
            # будут приходить только пока что-то играет
            print(f"Не удалось занять устройство вывода тишиной: {error!r}", file=sys.stderr)
            self.silence = None

    def _close_streams(self):
        for stream in (self.stream, self.silence):
            self._close_stream(stream)
        self.stream = self.silence = None

    @staticmethod
    def _close_stream(stream):
        if stream is not None:
            try:
                stream.close()
            except Exception:
                pass

    def close_writer(self):
        if self.writer is not None:
            try:
                self.writer.close()
            except Exception:
                pass
            self.writer = None

    def _callback(self, in_data, frame_count, time_info, status):
        # поток PortAudio: здесь нельзя блокироваться и владеть блокировкой
        now = time.perf_counter()
        self.last = now
        self.frames += frame_count
        # метка — время начала блока: callback отдаёт уже отыгранное, а не то,
        # что заиграет через период
        self.queue.put((now - frame_count / self.rate, in_data))
        while self.zero is None and self.queue.qsize() > PRE_ANCHOR_BLOCKS:
            self.queue.get_nowait()          # метку так и не дождались: звук слишком старый
        return (None, self.pyaudio.paContinue)

    def _write(self, when, data):
        """Ставит кадры по времени захвата и заполняет пропуски тишиной,
        чтобы дорожка сохраняла реальную длину куска.
        """
        frames = len(data) // (self.channels * 2)
        raw = int((when - self.zero) * self.rate) + self.shift
        if raw + frames <= 0:
            self.dropped += frames          # весь блок раньше первого кадра видео
            return
        if raw < 0:                         # раньше нуля дорожки только начало блока
            self.dropped += -raw
            data = data[-raw * self.channels * 2:]
            frames, raw = frames + raw, 0
        # назад не возвращаемся: записанное остаётся на своём месте
        position = max(self.written, raw)
        now = int((time.perf_counter() - self.zero) * self.rate) + self.shift
        limit = now + int(AHEAD_SECONDS * self.rate)
        end = position + frames
        if position >= limit:
            self.overflow += frames
            return
        if end > limit:
            self.overflow += end - limit
            data = data[:(limit - position) * self.channels * 2]
            frames = limit - position
        if position > self.written:
            self.writer.writeframes(ZERO * (position - self.written) * self.channels * 2)
            self.pad += position - self.written
        self.writer.writeframes(data)
        self.written = position + frames

    def _pad_to_now(self):
        """Дописывает тишину до фактической длины куска."""
        if self.zero is None:
            return
        now = int((time.perf_counter() - self.zero) * self.rate) + self.shift
        if now > self.written:
            self.writer.writeframes(ZERO * (now - self.written) * self.channels * 2)
            self.pad += now - self.written
            self.written = now

    def _silence(self, in_data, frame_count, time_info, status):
        return (ZERO * frame_count * self.output_channels * 2, self.pyaudio.paContinue)

    def _drain(self):
        """Пишет пришедшие кадры в WAV и следит за сменой устройства вывода."""
        last_check = 0.0
        while not self.stopped:
            data = None
            if self.zero is not None:        # до метки кадры только копятся в очереди
                try:
                    data = self.queue.get(timeout=0.2)
                except queue.Empty:
                    data = None
            else:
                time.sleep(0.2)
            with self.lock:
                if self.stopped:
                    break
                if self.writer is not None and self.zero is not None:
                    # перерыв считаем здесь: callback во время простоя не вызывается
                    self.gap = max(self.gap, time.perf_counter() - self.last)
                    if data is not None:
                        self._write(*data)
                now = time.monotonic()
                if now - last_check > 1.0:
                    last_check = now
                    self._check_device()

    def _check_device(self):
        """Переподключает потоки только при совпадении формата WAV;
        иначе устройство меняется со следующего куска.
        """
        if self.writer is None:
            return
        try:
            loopback = self.pa.get_default_wasapi_loopback()
        except Exception:
            return
        if loopback["index"] == self.device_index:
            return
        if (int(loopback["defaultSampleRate"]) == self.rate
                and loopback["maxInputChannels"] == self.channels):
            self.device_index = loopback["index"]
            self.output_index = self.pa.get_default_wasapi_device(d_out=True)["index"]
            self._open_streams()

    def _report(self):
        """Печатает длину дорожки, добавленную тишину и рассинхронизацию
        для проверки синхронизации на ноутбуке.
        """
        seconds = time.perf_counter() - self.started
        if seconds <= 0:
            return
        print(f"Звук куска: дорожка {self.written / self.rate:.2f} с при {seconds:.2f} с, "
              f"тишины добавлено {self.pad / self.rate:.2f} с, "
              f"до старта видео {self.dropped / self.rate:.2f} с, "
              f"сверх времени {self.overflow / self.rate:.2f} с, "
              f"поправка {self.shift_ms} мс, "
              f"макс перерыв {self.gap:.2f} с, {self.rate} Гц, {self.channels} канала",
              file=sys.stderr)
