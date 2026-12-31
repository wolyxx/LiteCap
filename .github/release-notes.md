Запись экрана для Windows: FFmpeg `ddagrab` + Intel Quick Sync (NVIDIA NVENC и CPU как
запас), предпросмотр с курсором, звук WASAPI по времени захвата, старт и стоп по F9.

## Установка

1. Распакуйте архив целиком: рядом с `LiteCap.exe` нужна папка `_internal`.
2. Установите FFmpeg: `winget install Gyan.FFmpeg` — в архив он не входит.
3. Запустите `LiteCap\LiteCap.exe`. Файлы пишутся в `Videos\LiteCap`.

## Что умеет

- Разрешение записи: как в мониторе (по умолчанию) либо 1080p, 720p, 480p; масштаб
  остаётся на видеокарте там, где кодировщик это умеет.
- Предпросмотр: ширина буфера 480, 720 или 1080 px, частота до 60 FPS, курсор поверх
  кадра, пауза пока окно перетаскивают.
- Звук: петля WASAPI с расстановкой кадров по времени захвата и нулевой точкой по первому
  видеокадру; запасной вариант — `virtual-audio-capturer` через dshow.
- Пауза внутри записи: куски `partNNN.mkv` склеиваются при сохранении в один файл.
- Интерфейс английский и русский, переключается без перезапуска.

Бинарник не подписан, поэтому SmartScreen один раз предупредит: «Подробнее» → «Выполнить
в любом случае». Архив собран GitHub Actions из этого тега тем же `LiteCap.spec`, что и
при локальной сборке.

---

Screen recorder for Windows: FFmpeg `ddagrab` with Intel Quick Sync (NVENC and CPU as
fallbacks), preview with the cursor, WASAPI loopback audio placed by capture time, F9 to
start and stop. FFmpeg is not bundled — install it with `winget install Gyan.FFmpeg`.
Unpack the whole archive: `_internal` has to stay next to `LiteCap.exe`. The binary is
unsigned, so SmartScreen warns once.
