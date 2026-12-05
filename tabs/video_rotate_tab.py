"""Rotacionar / espelhar vídeo com prévia ao vivo.

Dois modos:
* Rápido (sem perda): só reescreve a orientação nos metadados (display matrix)
  com `-display_rotation` + `-c copy`. Instantâneo, mas só para rotações em
  MP4/MOV/M4V — espelhamento exige recodificar.
* Recodificar: aplica `transpose`/`hflip`/`vflip` e gera um MP4 H.264.
"""
from __future__ import annotations

import os

import customtkinter as ctk
from PIL import Image

from core.ffmpeg import (EVEN_DIMENSIONS, H264_ARGS, MediaInfo, extract_frame,
                         mp4_audio_args, probe)
from ui import dialogs
from ui.base_tab import BaseTab, FileField, primary_button

QUICK_EXTS = {".mp4", ".mov", ".m4v"}
MODE_QUICK = "Rápido (sem perda)"
MODE_REENCODE = "Recodificar"
PREVIEW_BOX = (380, 300)


class VideoRotateTab(BaseTab):
    TAB_NAME = "Rotacionar Vídeo"
    ICON = "🔄"
    SUBTITLE = "Gire ou espelhe o vídeo com um clique. A prévia mostra o resultado na hora."

    def __init__(self, master, ctx):
        super().__init__(master, ctx)
        self.file_var = ctk.StringVar()
        self.info: MediaInfo | None = None
        self.frame: Image.Image | None = None
        # Transformação atual = espelha (se flip) e depois gira `rotation` graus no sentido horário.
        self.rotation = 0
        self.flip = False

        FileField(self.body, self.file_var, self.browse).pack(fill="x")

        main = ctk.CTkFrame(self.body, fg_color="transparent")
        main.pack(fill="both", expand=True, pady=(12, 0))
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(0, weight=1)

        # Prévia
        preview_card = ctk.CTkFrame(main)
        preview_card.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self.preview = ctk.CTkLabel(preview_card, text="Arraste um vídeo para cá\nou clique em “Escolher arquivo…”",
                                    text_color=("gray40", "gray60"), width=PREVIEW_BOX[0], height=PREVIEW_BOX[1])
        self.preview.pack(expand=True, padx=12, pady=12)
        self.state_label = ctk.CTkLabel(preview_card, text="", font=ctk.CTkFont(size=13, weight="bold"))
        self.state_label.pack(pady=(0, 12))

        # Controles
        controls = ctk.CTkFrame(main, fg_color="transparent", width=240)
        controls.grid(row=0, column=1, sticky="ns")

        grid = ctk.CTkFrame(controls, fg_color="transparent")
        grid.pack(fill="x")
        buttons = [
            ("↺  90° esquerda", lambda: self.rotate(-90)),
            ("↻  90° direita", lambda: self.rotate(90)),
            ("⇋  Espelhar ↔", self.flip_horizontal),
            ("⇵  Espelhar ↕", self.flip_vertical),
        ]
        for i, (text, cmd) in enumerate(buttons):
            ctk.CTkButton(grid, text=text, height=44, width=115, command=cmd).grid(
                row=i // 2, column=i % 2, padx=4, pady=4, sticky="ew")
        ctk.CTkButton(controls, text="Desfazer tudo", fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.reset).pack(fill="x", padx=4, pady=(4, 16))

        ctk.CTkLabel(controls, text="Modo", font=ctk.CTkFont(weight="bold"), anchor="w").pack(fill="x", padx=4)
        self.mode_var = ctk.StringVar(value=MODE_QUICK)
        self.mode_btn = ctk.CTkSegmentedButton(controls, values=[MODE_QUICK, MODE_REENCODE],
                                               variable=self.mode_var, command=lambda _: self.refresh())
        self.mode_btn.pack(fill="x", padx=4, pady=4)
        self.mode_hint = ctk.CTkLabel(controls, text="", wraplength=230, justify="left", anchor="w",
                                      text_color=("gray40", "gray60"), font=ctk.CTkFont(size=12))
        self.mode_hint.pack(fill="x", padx=4, pady=(0, 12))

        self.save_btn = primary_button(controls, "Salvar vídeo", self.save, state="disabled")
        self.save_btn.pack(fill="x", padx=4, side="bottom", pady=(0, 4))

        self.refresh()

    # ---- Carregamento ----------------------------------------------------- #
    def load_file(self, path):
        try:
            info = probe(path)
            if not info.has_video:
                raise ValueError("o arquivo não contém vídeo")
            frame = extract_frame(path, at=min(1.0, (info.duration or 2) / 2))
        except Exception as exc:
            dialogs.error("Erro", f"Não foi possível abrir o vídeo:\n{exc}")
            return
        self.file_var.set(path)
        self.info, self.frame = info, frame
        self.rotation, self.flip = 0, False
        self.refresh()

    # ---- Transformações --------------------------------------------------- #
    def rotate(self, degrees):
        self.rotation = (self.rotation + degrees) % 360
        self.refresh()

    def flip_horizontal(self):
        # H·R(r)·F == R(-r)·H·F
        self.rotation = (-self.rotation) % 360
        self.flip = not self.flip
        self.refresh()

    def flip_vertical(self):
        # V == R(180)·H
        self.flip_horizontal()
        self.rotate(180)

    def reset(self):
        self.rotation, self.flip = 0, False
        self.refresh()

    def describe(self) -> str:
        parts = []
        if self.rotation == 90:
            parts.append("90° horário")
        elif self.rotation == 180:
            parts.append("180°")
        elif self.rotation == 270:
            parts.append("90° anti-horário")
        if self.flip:
            parts.append("espelhado")
        return " + ".join(parts) if parts else "Sem alterações"

    def quick_available(self) -> bool:
        return (self.info is not None and not self.flip
                and os.path.splitext(self.info.path)[1].lower() in QUICK_EXTS)

    # ---- Interface -------------------------------------------------------- #
    def refresh(self):
        quick_ok = self.quick_available()
        if not quick_ok and self.mode_var.get() == MODE_QUICK and self.info is not None:
            self.mode_var.set(MODE_REENCODE)

        if self.mode_var.get() == MODE_QUICK:
            hint = ("Instantâneo e sem perda de qualidade: grava só a nova orientação no arquivo. "
                    "Funciona com MP4/MOV e apenas para rotações.")
            if self.info is not None and not quick_ok:
                hint = "Indisponível: " + ("espelhar exige recodificar." if self.flip
                                           else "o modo rápido só funciona com MP4/MOV.")
        else:
            hint = "Gera um novo MP4 (H.264, alta qualidade). Funciona com qualquer vídeo, mas demora mais."
        self.mode_hint.configure(text=hint)

        changed = self.rotation != 0 or self.flip
        self.save_btn.configure(state="normal" if self.info and changed else "disabled")
        self.state_label.configure(text=self.describe() if self.info else "")

        if self.frame is not None:
            img = self.frame
            if self.flip:
                img = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            if self.rotation:
                # PIL gira no sentido anti-horário.
                img = img.rotate(-self.rotation, expand=True)
            scale = min(PREVIEW_BOX[0] / img.width, PREVIEW_BOX[1] / img.height)
            size = (max(1, int(img.width * scale)), max(1, int(img.height * scale)))
            self._preview_img = ctk.CTkImage(light_image=img, dark_image=img, size=size)
            self.preview.configure(image=self._preview_img, text="")

    # ---- Processamento ---------------------------------------------------- #
    def video_filters(self) -> list[str]:
        filters = []
        if self.flip and self.rotation == 180:
            return ["vflip"]
        if self.flip:
            filters.append("hflip")
        filters += {0: [], 90: ["transpose=clock"], 180: ["hflip", "vflip"], 270: ["transpose=cclock"]}[self.rotation]
        return filters

    def save(self):
        if not self.info:
            return
        src = self.info.path
        quick = self.mode_var.get() == MODE_QUICK and self.quick_available()

        if quick:
            ext = os.path.splitext(src)[1].lower()
            out = self.ask_save_file(ext, [(ext[1:].upper(), f"*{ext}")], source=src, suffix="_rotacionado")
            if not out:
                return
            # display_rotation é absoluta e anti-horária; somamos à orientação que o arquivo já tem.
            new_rotation = (self.info.rotation - self.rotation) % 360
            if new_rotation > 180:
                new_rotation -= 360
            args = ["-display_rotation:v:0", str(new_rotation), "-i", src,
                    "-map", "0", "-c", "copy", "-map_metadata", "0", out]
        else:
            out = self.ask_save_file(".mp4", [("MP4", "*.mp4")], source=src, suffix="_rotacionado")
            if not out:
                return
            vf = ",".join(self.video_filters() + [EVEN_DIMENSIONS])
            args = ["-i", src, "-map", "0:v:0", "-map", "0:a?", "-vf", vf, *H264_ARGS,
                    *mp4_audio_args(self.info), "-movflags", "+faststart", out]

        duration = None if quick else self.info.duration
        self.runner.run(
            "Rotacionando vídeo",
            lambda job: job.ffmpeg(args, duration),
            on_success=lambda _: dialogs.info("Pronto!", f"Vídeo salvo em:\n{out}"),
        )
