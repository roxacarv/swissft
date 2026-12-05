"""Abas Dividir, Juntar e Converter vídeo."""
from __future__ import annotations

import os
import tempfile

import customtkinter as ctk

from core.ffmpeg import EVEN_DIMENSIONS, H264_ARGS, MediaInfo, probe
from core.timeutil import format_time, parse_time
from ui import dialogs
from ui.base_tab import BaseTab, FileField, primary_button, section


class TrimmableTab(BaseTab):
    """Base para abas que carregam um arquivo e oferecem campos Início/Fim."""

    def __init__(self, master, ctx):
        super().__init__(master, ctx)
        self.file_var = ctk.StringVar()
        self.start_var = ctk.StringVar(value="00:00:00.000")
        self.end_var = ctk.StringVar()
        self.info: MediaInfo | None = None

        FileField(self.body, self.file_var, self.browse).pack(fill="x")
        self.info_label = ctk.CTkLabel(self.body, text="", anchor="w", text_color=("gray40", "gray60"))
        self.info_label.pack(fill="x", pady=(4, 0))

        card = section(self.body, "Trecho (hh:mm:ss.mmm)")
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(0, 12))
        ctk.CTkLabel(row, text="Início").pack(side="left")
        ctk.CTkEntry(row, textvariable=self.start_var, width=130).pack(side="left", padx=(6, 20))
        ctk.CTkLabel(row, text="Fim").pack(side="left")
        ctk.CTkEntry(row, textvariable=self.end_var, width=130).pack(side="left", padx=6)
        ctk.CTkButton(row, text="Vídeo inteiro", width=110, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.reset_range).pack(side="right")

    def load_file(self, path):
        try:
            info = probe(path)
        except Exception as exc:
            dialogs.error("Erro", f"Não foi possível ler o arquivo:\n{exc}")
            return
        self.info = info
        self.file_var.set(path)
        details = []
        if info.duration:
            details.append(f"Duração: {format_time(info.duration)}")
        if info.has_video:
            details.append(f"{info.width}×{info.height} ({info.video_codec})")
        if info.has_audio:
            details.append(f"áudio {info.audio_codec}")
        self.info_label.configure(text="   •   ".join(details) or "Duração desconhecida")
        self.reset_range()

    def reset_range(self):
        self.start_var.set("00:00:00.000")
        self.end_var.set(format_time(self.info.duration) if self.info and self.info.duration else "")

    def read_range(self) -> tuple[float, float | None] | None:
        """Retorna (início, duração) em segundos, ou None se inválido (já avisa o usuário)."""
        try:
            start = parse_time(self.start_var.get() or "0")
            end = parse_time(self.end_var.get()) if self.end_var.get().strip() else None
        except ValueError:
            dialogs.error("Erro", "Tempo inválido. Use o formato hh:mm:ss ou hh:mm:ss.mmm.")
            return None
        total = self.info.duration if self.info else None
        if end is None:
            end = total
        if end is not None and end <= start:
            dialogs.error("Erro", "O fim precisa ser depois do início.")
            return None
        return start, (end - start) if end is not None else None

    @staticmethod
    def range_args(start: float) -> list[str]:
        """`-ss` vai antes do `-i` (busca rápida); a duração vai depois, via `duration_args`."""
        return ["-ss", f"{start:.3f}"] if start > 0 else []

    @staticmethod
    def duration_args(duration: float | None) -> list[str]:
        return ["-t", f"{duration:.3f}"] if duration else []


# --------------------------------------------------------------------------- #
class VideoSplitTab(TrimmableTab):
    TAB_NAME = "Dividir Vídeo"
    ICON = "✂️"
    SUBTITLE = "Recorte um trecho do vídeo."

    MODE_PRECISE = "Preciso (recodifica)"
    MODE_FAST = "Rápido (sem recodificar)"

    def __init__(self, master, ctx):
        super().__init__(master, ctx)
        card = section(self.body, "Modo")
        self.mode_var = ctk.StringVar(value=self.MODE_PRECISE)
        ctk.CTkSegmentedButton(card, values=[self.MODE_PRECISE, self.MODE_FAST],
                               variable=self.mode_var).pack(anchor="w", padx=14)
        ctk.CTkLabel(card, text="O modo rápido é instantâneo e sem perda, mas o corte cai no keyframe mais próximo "
                                "(pode começar alguns décimos antes).",
                     wraplength=520, justify="left", anchor="w", text_color=("gray40", "gray60"),
                     font=ctk.CTkFont(size=12)).pack(fill="x", padx=14, pady=(4, 12))

        primary_button(self.body, "Dividir vídeo", self.split).pack(fill="x", pady=(12, 0))

    def split(self):
        if not self.info:
            dialogs.error("Erro", "Escolha um vídeo primeiro.")
            return
        rng = self.read_range()
        if not rng:
            return
        start, duration = rng
        src = self.info.path
        fast = self.mode_var.get() == self.MODE_FAST

        if fast:
            ext = os.path.splitext(src)[1].lower() or ".mp4"
            out = self.ask_save_file(ext, [(ext[1:].upper(), f"*{ext}")], source=src, suffix="_trecho")
            if not out:
                return
            args = [*self.range_args(start), "-i", src, *self.duration_args(duration),
                    "-map", "0", "-c", "copy", "-avoid_negative_ts", "make_zero", out]
        else:
            out = self.ask_save_file(".mp4", [("MP4", "*.mp4")], source=src, suffix="_trecho")
            if not out:
                return
            args = [*self.range_args(start), "-i", src, *self.duration_args(duration),
                    "-map", "0:v:0?", "-map", "0:a?", "-vf", EVEN_DIMENSIONS, *H264_ARGS,
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out]

        self.runner.run("Dividindo vídeo", lambda job: job.ffmpeg(args, duration),
                        on_success=lambda _: dialogs.info("Pronto!", f"Vídeo salvo em:\n{out}"))


# --------------------------------------------------------------------------- #
class VideoJoinTab(BaseTab):
    TAB_NAME = "Juntar Vídeos"
    ICON = "🔗"
    SUBTITLE = ("Junta vídeos na ordem da lista, sem recodificar. "
                "Os vídeos precisam ter o mesmo codec, resolução e formato.")

    def __init__(self, master, ctx):
        super().__init__(master, ctx)
        self.files: list[str] = []

        bar = ctk.CTkFrame(self.body, fg_color="transparent")
        bar.pack(fill="x")
        ctk.CTkButton(bar, text="Adicionar vídeos…", command=self.add_files).pack(side="left")
        ctk.CTkButton(bar, text="Limpar lista", fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.clear).pack(side="left", padx=8)

        self.list_frame = ctk.CTkScrollableFrame(self.body, label_text="Arraste vídeos para cá")
        self.list_frame.pack(fill="both", expand=True, pady=12)

        primary_button(self.body, "Juntar vídeos", self.join).pack(fill="x")
        self.render()

    def on_files_dropped(self, paths):
        self.files.extend(paths)
        self.render()

    def add_files(self):
        self.files.extend(self.ask_open_files())
        self.render()

    def clear(self):
        self.files.clear()
        self.render()

    def move(self, index, delta):
        j = index + delta
        if 0 <= j < len(self.files):
            self.files[index], self.files[j] = self.files[j], self.files[index]
            self.render()

    def remove(self, index):
        self.files.pop(index)
        self.render()

    def render(self):
        for w in self.list_frame.winfo_children():
            w.destroy()
        if not self.files:
            ctk.CTkLabel(self.list_frame, text="Nenhum vídeo adicionado.",
                         text_color=("gray40", "gray60")).pack(pady=20)
            return
        for i, path in enumerate(self.files):
            row = ctk.CTkFrame(self.list_frame)
            row.pack(fill="x", pady=3)
            ctk.CTkLabel(row, text=f"{i + 1}.", width=30).pack(side="left", padx=(8, 0))
            ctk.CTkLabel(row, text=os.path.basename(path), anchor="w").pack(side="left", fill="x", expand=True, padx=8)
            ctk.CTkButton(row, text="✕", width=32, fg_color="#c0392b", hover_color="#962d22",
                          command=lambda i=i: self.remove(i)).pack(side="right", padx=(2, 8), pady=4)
            ctk.CTkButton(row, text="↓", width=32, command=lambda i=i: self.move(i, 1)).pack(side="right", padx=2)
            ctk.CTkButton(row, text="↑", width=32, command=lambda i=i: self.move(i, -1)).pack(side="right", padx=2)

    def join(self):
        if len(self.files) < 2:
            dialogs.error("Erro", "Adicione pelo menos dois vídeos.")
            return
        ext = os.path.splitext(self.files[0])[1].lower() or ".mp4"
        out = self.ask_save_file(ext, [(ext[1:].upper(), f"*{ext}")], source=self.files[0], suffix="_juntado")
        if not out:
            return
        if os.path.exists(out) and any(os.path.samefile(f, out) for f in self.files if os.path.exists(f)):
            dialogs.error("Erro", "O arquivo de saída não pode ser um dos vídeos de entrada.")
            return
        files = list(self.files)

        def work(job):
            total = 0.0
            for f in files:
                total += probe(f).duration or 0
            fd, list_path = tempfile.mkstemp(suffix=".txt", prefix="swissft_concat_")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    for f in files:
                        escaped = os.path.abspath(f).replace("'", r"'\''")
                        fh.write(f"file '{escaped}'\n")
                job.ffmpeg(["-f", "concat", "-safe", "0", "-i", list_path, "-c", "copy", out], total or None)
            finally:
                os.remove(list_path)

        self.runner.run("Juntando vídeos", work,
                        on_success=lambda _: dialogs.info("Pronto!", f"Vídeos juntados em:\n{out}"))


# --------------------------------------------------------------------------- #
FORMATS = {
    "MP4": (".mp4", "MP4"),
    "WebM": (".webm", "WebM"),
    "GIF": (".gif", "GIF"),
    "MP3": (".mp3", "MP3"),
    "AVI": (".avi", "AVI"),
    "OGG": (".ogg", "OGG"),
}
QUALITY = {  # rótulo -> fator de compressão 0..1
    "Alta (arquivo maior)": 0.0,
    "Média": 0.5,
    "Baixa (arquivo menor)": 0.9,
}


def _lerp(a: float, b: float, t: float) -> int:
    return int(round(a + (b - a) * t))


class VideoConvertTab(TrimmableTab):
    TAB_NAME = "Converter Formatos"
    ICON = "🎞️"
    SUBTITLE = "Converta vídeos e GIFs entre formatos, ou extraia o áudio."

    def __init__(self, master, ctx):
        super().__init__(master, ctx)
        card = section(self.body, "Saída")
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(0, 12))
        ctk.CTkLabel(row, text="Formato").pack(side="left")
        self.format_var = ctk.StringVar(value="MP4")
        ctk.CTkSegmentedButton(row, values=list(FORMATS), variable=self.format_var).pack(side="left", padx=(6, 20))
        ctk.CTkLabel(row, text="Qualidade").pack(side="left")
        self.quality_var = ctk.StringVar(value=next(iter(QUALITY)))
        ctk.CTkOptionMenu(row, values=list(QUALITY), variable=self.quality_var, width=170).pack(side="left", padx=6)

        primary_button(self.body, "Converter", self.convert).pack(fill="x", pady=(12, 0))

    def browse(self, filetypes=None):
        super().browse([("Vídeos/GIFs", "*.mp4 *.mkv *.mov *.avi *.webm *.gif *.m4v"), ("Todos os arquivos", "*.*")])

    def codec_args(self, fmt: str, t: float) -> list[str]:
        if fmt == "MP4":
            return ["-vf", EVEN_DIMENSIONS, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", str(_lerp(18, 40, t)),
                    "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart"]
        if fmt == "WebM":
            return ["-vf", EVEN_DIMENSIONS, "-c:v", "libvpx-vp9", "-b:v", "0", "-crf", str(_lerp(30, 50, t)),
                    "-row-mt", "1", "-c:a", "libopus"]
        if fmt == "GIF":
            # Paleta otimizada por vídeo: cores bem melhores que a paleta padrão.
            width = _lerp(480, 320, t)
            return ["-filter_complex",
                    f"fps=10,scale={width}:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse",
                    "-loop", "0"]
        if fmt == "MP3":
            return ["-vn", "-c:a", "libmp3lame", "-q:a", str(_lerp(2, 8, t))]
        if fmt == "AVI":
            return ["-vf", EVEN_DIMENSIONS, "-c:v", "mpeg4", "-q:v", str(_lerp(2, 25, t)), "-c:a", "libmp3lame"]
        if fmt == "OGG":
            return ["-vf", EVEN_DIMENSIONS, "-c:v", "libtheora", "-q:v", str(_lerp(8, 1, t)), "-c:a", "libvorbis"]
        raise ValueError(fmt)

    def convert(self):
        if not self.info:
            dialogs.error("Erro", "Escolha um arquivo primeiro.")
            return
        rng = self.read_range()
        if not rng:
            return
        start, duration = rng
        fmt = self.format_var.get()
        ext, label = FORMATS[fmt]
        if fmt == "MP3" and not self.info.has_audio:
            dialogs.error("Erro", "Este arquivo não tem áudio para extrair.")
            return
        out = self.ask_save_file(ext, [(label, f"*{ext}")], source=self.info.path, suffix="_convertido")
        if not out:
            return
        args = [*self.range_args(start), "-i", self.info.path, *self.duration_args(duration),
                *self.codec_args(fmt, QUALITY[self.quality_var.get()]), out]
        self.runner.run(f"Convertendo para {fmt}", lambda job: job.ffmpeg(args, duration),
                        on_success=lambda _: dialogs.info("Pronto!", f"Arquivo salvo em:\n{out}"))
