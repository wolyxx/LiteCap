"""Проверка разрешения записи, аргументов FFmpeg и отката zero-copy.

    python tests/test_video_size.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import _console  # noqa: E402

_console.enable()
from app import encoders  # noqa: E402

FAILS = []


def check(name, got, want):
    ok = got == want
    tail = "" if ok else f" — ожидалось {want}"
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {got}{tail}")
    if not ok:
        FAILS.append(name)


print("-- размер кадра --")
check("как в системе", encoders.frame_size((1920, 1080), 0), None)
check("720p на 16:9", encoders.frame_size((1920, 1080), 720), (1280, 720))
check("480p на 16:9", encoders.frame_size((1920, 1080), 480), (852, 480))
check("1080p на 16:9 — весь экран", encoders.frame_size((1920, 1080), 1080), (1920, 1080))
check("720p на 16:10", encoders.frame_size((1920, 1200), 720), (1152, 720))
check("720p на 4:3", encoders.frame_size((1024, 768), 720), (960, 720))
check("ширина нечётная -> чётная", encoders.frame_size((1366, 768), 480), (854, 480))
check("экрана нет", encoders.frame_size(None, 720), None)
odd = [size for screen in ((1366, 768), (1600, 900), (1920, 1080), (2560, 1440), (1024, 600))
       for height in (1080, 720, 480)
       for size in [encoders.frame_size(screen, height)] if size and (size[0] % 2 or size[1] % 2)]
check("нечётных сторон нет", odd, [])

print("\n-- варианты на экране --")
check("1920x1080: влезают все", [encoders.fits((1920, 1080), encoders.frame_size((1920, 1080), h))
                                 for h in (1080, 720, 480)], [True, True, True])
check("1366x768: 1080p не влезает", encoders.fits((1366, 768), encoders.frame_size((1366, 768), 1080)),
      False)
check("1280x720: 720p впритык", encoders.fits((1280, 720), encoders.frame_size((1280, 720), 720)), True)
check("пропорции шире экрана не предлагаем",
      encoders.fits((1024, 768), encoders.frame_size((1024, 768), 1080)), False)

print("\n-- кто масштабирует на видеокарте --")
check("QSV", encoders.scales_on_gpu("Intel H.264", True), True)
check("NVIDIA", encoders.scales_on_gpu("NVIDIA H.264", True), False)
check("AMD", encoders.scales_on_gpu("AMD H.264", True), False)
check("CPU без zero-copy", encoders.scales_on_gpu("CPU H.264", False), False)
check("QSV без zero-copy", encoders.scales_on_gpu("Intel H.264", False), False)

print("\n-- команды FFmpeg: «как в системе» не изменилась --")
GOLDEN = {   # эталонные аргументы для полного кадра
    "Intel H.264 zero-copy": ["-init_hw_device", "d3d11va", "-f", "lavfi", "-i",
                              "ddagrab=framerate=60,hwmap=mode=direct:derive_device=qsv,format=qsv"],
    "Intel H.264 память": ["-f", "lavfi", "-i", "ddagrab=framerate=60", "-vf",
                           "hwdownload,format=bgra,format=nv12"],
    "NVIDIA H.264 zero-copy": ["-f", "lavfi", "-i", "ddagrab=framerate=60"],
}
for label, args in GOLDEN.items():
    name, mode = label.rsplit(" ", 1)
    zero_copy = mode == "zero-copy"
    check(f"{label}", encoders.capture_args(name, "60", zero_copy), args)
    check(f"{label} — размер None", encoders.capture_args(name, "60", zero_copy, None), args)

print("\n-- команды FFmpeg: выбрано разрешение --")
size = (1280, 720)
check("720p QSV остаётся на видеокарте",
      encoders.capture_args("Intel H.264", "60", True, size),
      ["-init_hw_device", "d3d11va", "-f", "lavfi", "-i",
       "ddagrab=framerate=60,hwmap=mode=direct:derive_device=qsv,format=qsv,"
       "vpp_qsv=w=1280:h=720"])
check("720p NVIDIA спускается в память",
      encoders.capture_args("NVIDIA H.264", "60", True, size),
      ["-f", "lavfi", "-i", "ddagrab=framerate=60", "-vf",
       "hwdownload,format=bgra,scale=1280:720,format=nv12"])
check("720p CPU", encoders.capture_args("CPU H.264", "30", False, size),
      ["-f", "lavfi", "-i", "ddagrab=framerate=30", "-vf",
       "hwdownload,format=bgra,scale=1280:720,format=nv12"])
check("масштаб стоит после скачивания и до nv12",
      encoders.capture_args("CPU H.264", "60", False, size)[-1].split(","),
      ["hwdownload", "format=bgra", "scale=1280:720", "format=nv12"])
check("zero-copy снят там, где масштаб в памяти",
      "hwdownload" in " ".join(encoders.capture_args("NVIDIA H.264", "60", True, size)), True)

print("\n-- физический размер экрана --")
check("выбор экрана — физический размер", encoders.physical_size((738, 540), 1.5), (1107, 810))
check("минимум физического размера", encoders.physical_size((1, 1), 1), (2, 2))

print("\n-- запись проверяется в test_recording.py --")

print("\n-- команды для сравнения (экран 1920x1080, качество 5) --")
for height in (0, 1080, 720, 480):
    frame = encoders.frame_size((1920, 1080), height)
    label = "как в системе" if frame is None else f"{height}p"
    for name, zero_copy in (("Intel H.264", True), ("NVIDIA H.264", True), ("CPU H.264", False)):
        args = ["ffmpeg", "-hide_banner", "-y"]
        args += encoders.capture_args(name, "60", zero_copy, frame)
        args += encoders.video_args(name, encoders.quality_value(5))
        args += ["-c:a", "aac", "-b:a", "160k", "out.mkv"]
        print(f"    {label:14} {name:12} {' '.join(args)}")

print()
print("ИТОГ:", "разрешение записи в порядке" if not FAILS else f"провалено {len(FAILS)}: {FAILS}")
sys.exit(1 if FAILS else 0)
