"""Wrappers finos sobre os binários `ffmpeg` e `ffprobe`.

Nada aqui toca em Tkinter: as funções podem rodar em threads de trabalho.
"""
from __future__ import annotations

import io
import json
import shutil
import subprocess
import threading
from collections import deque
from dataclasses import dataclass
from typing import Callable

from PIL import Image


class FFmpegError(RuntimeError):
    """O ffmpeg/ffprobe terminou com erro. `str(err)` traz o fim do stderr."""


class Cancelled(Exception):
    """A operação foi cancelada pelo usuário."""


def missing_binaries() -> list[str]:
    return [b for b in ("ffmpeg", "ffprobe") if shutil.which(b) is None]


# --------------------------------------------------------------------------- #
# Probe
# --------------------------------------------------------------------------- #
@dataclass
class MediaInfo:
    path: str
    duration: float | None
    coded_width: int
    coded_height: int
    rotation: int  # rotação do display matrix, graus anti-horários (convenção do ffprobe)
    has_video: bool
    has_audio: bool
    format_name: str
    video_codec: str = ""
    audio_codec: str = ""

    @property
    def width(self) -> int:
        """Largura como o vídeo é exibido (o ffmpeg auto-rotaciona ao decodificar)."""
        return self.coded_height if self.rotation % 180 else self.coded_width

    @property
    def height(self) -> int:
        return self.coded_width if self.rotation % 180 else self.coded_height


def _stream_rotation(stream: dict) -> int:
    for sd in stream.get("side_data_list", []) or []:
        if "rotation" in sd:
            return int(round(float(sd["rotation"])))
    rotate_tag = (stream.get("tags") or {}).get("rotate")
    if rotate_tag:
        # A tag antiga "rotate" é horária; o display matrix é anti-horário.
        return -int(rotate_tag)
    return 0


def probe(path: str) -> MediaInfo:
    cmd = ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise FFmpegError(res.stderr.strip() or "ffprobe falhou")
    data = json.loads(res.stdout or "{}")
    streams = data.get("streams", [])
    fmt = data.get("format", {})

    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not (s.get("disposition") or {}).get("attached_pic")), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration = None
    for candidate in (fmt.get("duration"), (video or {}).get("duration"), (audio or {}).get("duration")):
        try:
            duration = float(candidate)
            break
        except (TypeError, ValueError):
            continue

    return MediaInfo(
        path=path,
        duration=duration,
        coded_width=int((video or {}).get("width") or 0),
        coded_height=int((video or {}).get("height") or 0),
        rotation=_stream_rotation(video) if video else 0,
        has_video=video is not None,
        has_audio=audio is not None,
        format_name=fmt.get("format_name", ""),
        video_codec=(video or {}).get("codec_name", ""),
        audio_codec=(audio or {}).get("codec_name", ""),
    )


def extract_frame(path: str, at: float = 1.0) -> Image.Image:
    """Retorna um quadro do vídeo (já com auto-rotação aplicada) como imagem PIL."""
    for seek in (at, 0.0):
        cmd = ["ffmpeg", "-v", "error", "-nostdin", "-ss", str(seek), "-i", path,
               "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-"]
        res = subprocess.run(cmd, capture_output=True)
        if res.returncode == 0 and res.stdout:
            img = Image.open(io.BytesIO(res.stdout))
            img.load()
            return img
    raise FFmpegError(res.stderr.decode(errors="replace").strip() or "não foi possível extrair um quadro")


# --------------------------------------------------------------------------- #
# Execução com progresso
# --------------------------------------------------------------------------- #
class FFmpegProcess:
    """Executa o ffmpeg reportando progresso (0..1) e permitindo cancelamento."""

    def __init__(self, args: list[str], duration: float | None = None):
        self.args = args
        self.duration = duration if duration and duration > 0 else None
        self._proc: subprocess.Popen | None = None
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()

    def run(self, on_progress: Callable[[float | None], None] | None = None) -> None:
        cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-loglevel", "error",
               "-progress", "pipe:1", "-nostats", *self.args]
        self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                      text=True, errors="replace")
        stderr_tail: deque[str] = deque(maxlen=40)
        reader = threading.Thread(target=lambda: stderr_tail.extend(self._proc.stderr), daemon=True)
        reader.start()

        if self._cancelled:  # cancelado antes de iniciar
            self._proc.terminate()

        for line in self._proc.stdout:
            key, _, value = line.strip().partition("=")
            if key == "out_time_us" and on_progress:
                try:
                    seconds = int(value) / 1_000_000
                except ValueError:
                    continue
                on_progress(min(seconds / self.duration, 1.0) if self.duration else None)

        self._proc.wait()
        reader.join(timeout=2)
        if self._cancelled:
            raise Cancelled()
        if self._proc.returncode != 0:
            raise FFmpegError("".join(stderr_tail).strip() or f"ffmpeg saiu com código {self._proc.returncode}")
        if on_progress:
            on_progress(1.0)


# --------------------------------------------------------------------------- #
# Argumentos reutilizáveis
# --------------------------------------------------------------------------- #
_MP4_COPYABLE_AUDIO = {"aac", "mp3", "alac", "ac3", "eac3", "opus", "flac"}

#: H.264 com qualidade visualmente sem perdas; dimensões forçadas a pares (exigência do yuv420p).
H264_ARGS = ["-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p"]
EVEN_DIMENSIONS = "scale=trunc(iw/2)*2:trunc(ih/2)*2"


def mp4_audio_args(info: MediaInfo) -> list[str]:
    """Copia o áudio se o MP4 aceitar o codec; senão converte para AAC."""
    if not info.has_audio:
        return ["-an"]
    if info.audio_codec in _MP4_COPYABLE_AUDIO:
        return ["-c:a", "copy"]
    return ["-c:a", "aac", "-b:a", "192k"]
