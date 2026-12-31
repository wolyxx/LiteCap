"""Общие константы приложения."""
import os

APP_NAME = "LiteCap"
VERSION = "1.0.0"

PREVIEW_REPORT = 2
PREVIEW_FPS = 60
PREVIEW_WIDTH = 720
PREVIEW_SIZES = (480, 720, 1080)
PREVIEW_STATS = bool(os.environ.get("LITECAP_PREVIEW_STATS"))
PREVIEW_STAGES = ("frame", "scale", "paint")

VIDEO_NATIVE = 0
VIDEO_SIZES = (1080, 720, 480)
ZERO_COPY_RETRY = 3

AUDIO = "virtual-audio-capturer"
WASAPI, DSHOW = "wasapi", "dshow"
