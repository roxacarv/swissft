"""Extrai quadros de um vídeo/GIF, deixa escolher e reordenar, e exporta PNGs (ZIP ou pasta)."""
from __future__ import annotations

import os
import shutil
import tempfile
import zipfile
from tkinter import filedialog

import customtkinter as ctk
from PIL import Image

from core.ffmpeg import probe
from ui import dialogs
from ui.base_tab import BaseTab, FileField
from ui.reorder_window import ReorderWindow
from ui.thumb_grid import ThumbGrid

MAX_FRAMES_WARNING = 300


def _open_image(path: str) -> Image.Image:
    with Image.open(path) as img:
        img.load()
        return img.copy()


class VideoToImagesTab(BaseTab):
    TAB_NAME = "Vídeo -> Imagens"
    ICON = "🖼️"
    SUBTITLE = "Extraia quadros, clique para selecionar (na ordem desejada) e exporte como PNG."

    def __init__(self, master, ctx):
        super().__init__(master, ctx)
        self.file_var = ctk.StringVar()
        self.fps_var = ctk.StringVar(value="1")
        self.frame_paths: list[str] = []
        self._tmp: tempfile.TemporaryDirectory | None = None

        FileField(self.body, self.file_var, self.browse).pack(fill="x")

        bar = ctk.CTkFrame(self.body, fg_color="transparent")
        bar.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(bar, text="Quadros por segundo:").pack(side="left")
        ctk.CTkEntry(bar, textvariable=self.fps_var, width=60).pack(side="left", padx=6)
        ctk.CTkButton(bar, text="Extrair", width=90, command=self.extract).pack(side="left", padx=6)
        self.next_btn = ctk.CTkButton(bar, text="Próximo (organizar) →", state="disabled",
                                      fg_color="#e67e22", hover_color="#ca6b15", command=self.open_reorder)
        self.next_btn.pack(side="right")
        ctk.CTkButton(bar, text="Selecionar todos", width=130, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=lambda: self.thumbs.select_all()).pack(side="right", padx=8)

        self.thumbs = ThumbGrid(self.body, label_text="Clique nos quadros para selecionar",
                              on_change=self.on_selection)
        self.thumbs.pack(fill="both", expand=True, pady=12)

    def browse(self, filetypes=None):
        super().browse([("Vídeos/GIFs", "*.mp4 *.gif *.mov *.avi *.webm *.mkv"), ("Todos os arquivos", "*.*")])

    def load_file(self, path):
        self.file_var.set(path)
        self.extract()

    def on_selection(self, selected):
        self.next_btn.configure(state="normal" if selected else "disabled")

    def extract(self):
        src = self.file_var.get()
        if not src:
            dialogs.error("Erro", "Escolha um vídeo primeiro.")
            return
        try:
            fps = float(self.fps_var.get().replace(",", "."))
            if fps <= 0:
                raise ValueError
        except ValueError:
            dialogs.error("Erro", "FPS inválido. Use um número maior que zero (ex.: 1, 0.5, 10).")
            return
        try:
            duration = probe(src).duration
        except Exception as exc:
            dialogs.error("Erro", f"Não foi possível ler o vídeo:\n{exc}")
            return
        if duration and duration * fps > MAX_FRAMES_WARNING and not dialogs.ask_yes_no(
                "Muitos quadros", f"Isso vai gerar cerca de {int(duration * fps)} quadros. Continuar?"):
            return

        if self._tmp:
            self._tmp.cleanup()
        self._tmp = tempfile.TemporaryDirectory(prefix="swissft_frames_")
        out_dir = self._tmp.name
        self.thumbs.clear()
        self.frame_paths = []

        def work(job):
            job.ffmpeg(["-i", src, "-vf", f"fps={fps}", os.path.join(out_dir, "quadro_%04d.png")], duration)
            return sorted(os.path.join(out_dir, f) for f in os.listdir(out_dir))

        self.runner.run("Extraindo quadros", work, on_success=self.show_frames)

    def show_frames(self, paths):
        if not paths:
            dialogs.warning("Aviso", "Nenhum quadro foi extraído. Verifique o FPS ou o arquivo.")
            return
        self.frame_paths = paths
        for p in paths:
            with Image.open(p) as img:
                self.thumbs.add(img, os.path.splitext(os.path.basename(p))[0])

    def open_reorder(self):
        items = [self.frame_paths[i] for i in self.thumbs.selected]
        ReorderWindow(self, "Reordenar quadros", items,
                      thumbnail=_open_image,
                      label=lambda p: os.path.basename(p),
                      actions=[("Exportar ZIP", self.export_zip), ("Salvar numa pasta", self.export_folder)])

    def export_zip(self, paths, window):
        out = filedialog.asksaveasfilename(parent=window, initialdir=self.initial_dir(), defaultextension=".zip",
                                           filetypes=[("ZIP", "*.zip")])
        if not out:
            return
        try:
            with zipfile.ZipFile(out, "w") as zf:
                for i, p in enumerate(paths, 1):
                    zf.write(p, f"{i:03d}_{os.path.basename(p)}")
        except OSError as exc:
            dialogs.error("Erro", f"Falha ao criar ZIP:\n{exc}")
            return
        window.destroy()
        dialogs.info("Pronto!", f"ZIP salvo em:\n{out}")

    def export_folder(self, paths, window):
        folder = filedialog.askdirectory(parent=window, initialdir=self.initial_dir())
        if not folder:
            return
        try:
            for i, p in enumerate(paths, 1):
                shutil.copyfile(p, os.path.join(folder, f"{i:03d}_{os.path.basename(p)}"))
        except OSError as exc:
            dialogs.error("Erro", f"Falha ao salvar imagens:\n{exc}")
            return
        window.destroy()
        dialogs.info("Pronto!", f"{len(paths)} imagens salvas em:\n{folder}")
