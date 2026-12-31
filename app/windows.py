"""Вызовы Windows API, используемые окном LiteCap."""
import ctypes
import subprocess
import sys
from ctypes import wintypes

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
WM_ENTERSIZEMOVE = 0x0231
WM_EXITSIZEMOVE = 0x0232


def set_blur(hwnd: int, on: bool) -> None:
    """Включает или отключает размытие фона Windows 10/11.
    При перетаскивании блюр отключают из-за перерисовки DWM.
    """
    class Accent(ctypes.Structure):
        _fields_ = [("state", ctypes.c_int), ("flags", ctypes.c_int),
                    ("color", ctypes.c_uint), ("animation", ctypes.c_int)]

    class Data(ctypes.Structure):
        _fields_ = [("attribute", ctypes.c_int), ("data", ctypes.c_void_p),
                    ("size", ctypes.c_size_t)]

    accent = Accent(4 if on else 0, 0, 0x99333333, 0)
    data = Data(19, ctypes.cast(ctypes.pointer(accent), ctypes.c_void_p),
                ctypes.sizeof(accent))
    ctypes.windll.user32.SetWindowCompositionAttribute(
        wintypes.HWND(hwnd), ctypes.byref(data))


def enable_blur(hwnd: int) -> None:
    """Включает размытие и скругление углов Windows 11."""
    set_blur(hwnd, True)
    corner = ctypes.c_int(2)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(
        wintypes.HWND(hwnd), 33, ctypes.byref(corner), 4)


def message_id(message: int | None) -> int | None:
    """Возвращает номер сообщения из указателя MSG, либо None."""
    if sys.platform != "win32" or not message:
        return None
    try:
        return ctypes.cast(int(message), ctypes.POINTER(wintypes.MSG)).contents.message
    except (TypeError, ValueError, OSError):
        return None


def event_type(value: object) -> str:
    """Преобразует QByteArray или bytes Qt в текст события."""
    try:
        return bytes(value).decode()
    except (TypeError, UnicodeDecodeError):
        return ""


def set_app_user_model_id() -> None:
    """Задаёт группу LiteCap в панели задач Windows."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LiteCap.ScreenRecorder")
    except Exception as exc:
        print(f"Не удалось задать AppUserModelID: {exc}", file=sys.stderr)
