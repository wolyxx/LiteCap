# LiteCap

A lightweight open-source screen recorder for Windows.

![Screenshot](assets/screenshot1.png)

## Installation

1. Install FFmpeg (PowerShell): `winget install Gyan.FFmpeg`.
2. Download the zip from the [latest release](https://github.com/wolyxx/LiteCap/releases/latest).
3. Unzip it anywhere and run `LiteCap.exe`. Keep the `_internal` folder next to it.

Python is not required. The app is not code-signed, so Windows SmartScreen may show a warning.

## Usage

Click **Start recording** or press **F9**. Recordings are saved as MKV files in `Videos\LiteCap` by default.

In Settings you can change the encoder, video resolution, FPS, compression (1=lowest compression, 10=highest compression), audio source, file save path and language (English or Russian). The preview can be disabled to reduce load.

Desktop audio is being recorded, but not the microphone.

## Troubleshooting

- **No working encoder:** run `ffmpeg -version` to check that FFmpeg is installed.
- **Intel encoder is missing on a laptop with two GPUs:** add `ffmpeg.exe` under Settings → System → Display → Graphics and choose "Power saving".
- **Recording stops right after it starts:** turn off Zero-copy.
- **Saving failed:** the recording parts and `ffmpeg.log` are kept in a `parts_...` folder inside your save path.

## Building from source

Requires Python 3.10+ and FFmpeg.

```
git clone https://github.com/wolyxx/LiteCap.git
cd LiteCap
pip install -r requirements.txt
python litecap.py
```

To build the exe:

```
pip install -r requirements-dev.txt
pyinstaller LiteCap.spec
```

## License

MIT
