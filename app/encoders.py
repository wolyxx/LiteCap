"""Кодировщики видео и формирование аргументов FFmpeg."""
import subprocess

# name: (кодировщик FFmpeg, параметры, вход zero-copy)
# {q} заменяется значением сжатия; вход: "qsv", "d3d11" или None — только память
ENCODERS = {
    "Intel H.264": ("h264_qsv", "-preset veryfast -global_quality {q}", "qsv"),
    "Intel HEVC": ("hevc_qsv", "-preset veryfast -global_quality {q}", "qsv"),
    "Intel AV1": ("av1_qsv", "-preset veryfast -global_quality {q}", "qsv"),
    "NVIDIA H.264": ("h264_nvenc", "-preset p2 -rc vbr -cq {q} -b:v 0", "d3d11"),
    "NVIDIA HEVC": ("hevc_nvenc", "-preset p2 -rc vbr -cq {q} -b:v 0", "d3d11"),
    "NVIDIA AV1": ("av1_nvenc", "-preset p2 -rc vbr -cq {q} -b:v 0", "d3d11"),
    "AMD H.264": ("h264_amf", "-quality speed -rc cqp -qp_i {q} -qp_p {q}", None),
    "AMD HEVC": ("hevc_amf", "-quality speed -rc cqp -qp_i {q} -qp_p {q}", None),
    "AMD AV1": ("av1_amf", "-quality speed", None),
    "CPU H.264": ("libx264", "-preset ultrafast -crf {q}", None),
    "CPU HEVC": ("libx265", "-preset ultrafast -crf {q}", None),
    "CPU AV1": ("libsvtav1", "-preset 12 -crf {q}", None),
}


def frame_size(screen, height):
    """Сохраняет пропорции экрана и делает обе стороны чётными для nv12."""
    if not height or not screen:
        return None
    width = round(height * screen[0] / screen[1])
    return max(2, width - width % 2), max(2, height - height % 2)


def fits(screen, size):
    """Влезает ли кадр в экран: вариант выше разрешения монитора не предлагаем."""
    return size is None or screen is None or (size[0] <= screen[0] and size[1] <= screen[1])


def physical_size(size: tuple[int, int], ratio: float) -> tuple[int, int]:
    """Переводит логический размер экрана в физические пиксели."""
    width, height = size
    return max(2, round(width * ratio)), max(2, round(height * ratio))


def scales_on_gpu(name, zero_copy):
    """Масштабирование на GPU без копии в память поддерживает только QSV;
    остальные zero-copy пути используют память.
    """
    return bool(zero_copy) and ENCODERS[name][2] == "qsv"


def capture_args(name, fps, zero_copy=False, size=None):
    """Возвращает аргументы съёмки.
    Zero-copy сохраняет кадры на видеокарте; масштаб в памяти его отключает.
    """
    source = f"ddagrab=framerate={fps}"
    input_kind = ENCODERS[name][2] if zero_copy else None
    if size and not scales_on_gpu(name, zero_copy):
        input_kind = None      # масштабировать на видеокарте этот путь не умеет
    if input_kind == "d3d11":
        return ["-f", "lavfi", "-i", source]
    if input_kind == "qsv":
        # ddagrab отдаёт кадры d3d11, кодировщику qsv их надо перемапить без копии;
        # -init_hw_device — глобальная опция, её место в команде не важно
        chain = f"{source},hwmap=mode=direct:derive_device=qsv,format=qsv"
        if size:
            chain += f",vpp_qsv=w={size[0]}:h={size[1]}"
        return ["-init_hw_device", "d3d11va", "-f", "lavfi", "-i", chain]
    scale = f",scale={size[0]}:{size[1]}" if size else ""
    return ["-f", "lavfi", "-i", source,
            "-vf", f"hwdownload,format=bgra{scale},format=nv12"]


def quality_value(level):
    """Уровень сжатия 1..10 в значение FFmpeg: 1 -> 18, 5 -> 26, 10 -> 36."""
    return 16 + 2 * level


def video_args(name, quality):
    codec, options, _ = ENCODERS[name]
    return ["-c:v", codec, *options.format(q=quality).split()]


def works(name):
    """Пробует закодировать один кадр: проверяет и кодировщик, и драйверы."""
    command = ["ffmpeg", "-hide_banner", "-f", "lavfi", "-i", "color=size=640x360:rate=30",
               "-frames:v", "1", "-pix_fmt", "nv12", *video_args(name, quality_value(5)),
               "-f", "null", "-"]
    try:
        result = subprocess.run(command, capture_output=True, timeout=10,
                                creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def available():
    return [name for name in ENCODERS if works(name)]
