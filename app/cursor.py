"""Позиция и изображение курсора Windows поверх кадра предпросмотра.

`placement()` — чистая арифметика без Qt; bytes в BGRA возвращаются без Qt,
а окно само создаёт из них QImage.
"""
import ctypes
import sys
from ctypes import wintypes

DI_NORMAL = 0x0003
CURSOR_SHOWING = 0x0001
BI_RGB = 0
DIB_RGB_COLORS = 0


def placement(pos, hotspot, size, frame, target):
    """Возвращает прямоугольник курсора в предпросмотре или `None`.
    Масштаб берётся от кадра, а не от логических координат Qt.
    """
    if not frame[0] or not frame[1] or not target[0] or not target[1]:
        return None
    scale = min(target[0] / frame[0], target[1] / frame[1])   # предпросмотр с полями
    x, y = pos
    if x < 0 or y < 0 or x >= frame[0] or y >= frame[1]:
        return None                          # курсор на другом мониторе или за краем
    width, height = size
    left = round((x - hotspot[0]) * scale)
    top = round((y - hotspot[1]) * scale)
    return left, top, max(1, round(width * scale)), max(1, round(height * scale))


def state():
    """Возвращает `(x, y, дескриптор)` в физических пикселях или `None`."""
    if sys.platform != "win32":
        return None

    class Info(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD),
                    ("hCursor", wintypes.HANDLE), ("pt", wintypes.POINT)]

    info = Info(ctypes.sizeof(Info))
    if not ctypes.windll.user32.GetCursorInfo(ctypes.byref(info)):
        return None
    if not (info.flags & CURSOR_SHOWING) or not info.hCursor:
        return None
    return info.pt.x, info.pt.y, info.hCursor


def pixels(handle):
    """Возвращает BGRA курсора через DrawIconEx.
    Пустая альфа означает необходимость запасной стрелки.
    """
    if sys.platform != "win32":
        return None

    class IconInfo(ctypes.Structure):
        _fields_ = [("fIcon", wintypes.BOOL), ("xHotspot", wintypes.DWORD),
                    ("yHotspot", wintypes.DWORD), ("hbmMask", wintypes.HBITMAP),
                    ("hbmColor", wintypes.HBITMAP)]

    class BitmapInfoHeader(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long),
                    ("biHeight", ctypes.c_long), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                    ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    class Bitmap(ctypes.Structure):
        _fields_ = [("bmType", ctypes.c_long), ("bmWidth", ctypes.c_long),
                    ("bmHeight", ctypes.c_long), ("bmWidthBytes", ctypes.c_long),
                    ("bmPlanes", wintypes.WORD), ("bmBitsPixel", wintypes.WORD),
                    ("bmBits", ctypes.c_void_p)]

    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    icon = IconInfo()
    if not user32.GetIconInfo(wintypes.HANDLE(handle), ctypes.byref(icon)):
        return None
    try:
        mono = not icon.hbmColor
        source = icon.hbmColor or icon.hbmMask
        shape = Bitmap()
        if not source or not gdi32.GetObjectW(wintypes.HBITMAP(source), ctypes.sizeof(shape),
                                              ctypes.byref(shape)):
            return None
        # у монохромного курсора маска — вторая половина того же битмапа
        height = abs(shape.bmHeight) // 2 if mono else abs(shape.bmHeight)
        width = shape.bmWidth
        if not width or not height:
            return None
        header = BitmapInfoHeader()
        header.biSize = ctypes.sizeof(BitmapInfoHeader)
        header.biWidth, header.biHeight = width, -height   # отрицательная — сверху вниз
        header.biPlanes, header.biBitCount, header.biCompression = 1, 32, BI_RGB
        screen = user32.GetDC(0)
        memory = gdi32.CreateCompatibleDC(screen)
        bits = ctypes.c_void_p()
        dib = gdi32.CreateDIBSection(screen, ctypes.byref(header), DIB_RGB_COLORS,
                                     ctypes.byref(bits), None, 0)
        try:
            data = b""
            if memory and dib and bits:
                old = gdi32.SelectObject(memory, dib)
                if user32.DrawIconEx(memory, 0, 0, wintypes.HANDLE(handle), width, height,
                                     0, None, DI_NORMAL):
                    data = ctypes.string_at(bits, width * height * 4)
                gdi32.SelectObject(memory, old)
        finally:
            if dib:
                gdi32.DeleteObject(wintypes.HBITMAP(dib))
            if memory:
                gdi32.DeleteDC(memory)
            user32.ReleaseDC(0, screen)
    finally:
        _release(icon)
    if not data or not any(data[3::4]):
        return None
    return width, height, icon.xHotspot, icon.yHotspot, data


def _release(icon):
    for bitmap in (icon.hbmColor, icon.hbmMask):
        if bitmap:
            ctypes.windll.gdi32.DeleteObject(wintypes.HBITMAP(bitmap))
