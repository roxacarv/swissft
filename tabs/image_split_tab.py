"""Dividir imagem em pedaços (grade, faixas, tamanho fixo ou proporção).

Interface CustomTkinter do antigo "Split Img Tool"; a matemática fica em core/image_splitter.py.
"""
from __future__ import annotations

import os
import tempfile
import tkinter as tk
from tkinter import filedialog

import customtkinter as ctk
from PIL import Image, ImageTk

from core.image_splitter import (OUTPUT_FORMATS, SplitParams, compute_output_size,
                                 compute_tile_geometry, default_format, load_image, split_image)
from ui import dialogs
from ui.base_tab import BaseTab, primary_button

IMAGE_TYPES = [("Imagens", "*.png *.jpg *.jpeg *.webp *.bmp *.gif"), ("Todos os arquivos", "*.*")]
MODES = {  # rótulo -> modo do motor
    "Grade": "grid",
    "Colunas": "vertical",
    "Linhas": "horizontal",
    "Tamanho fixo": "fixed",
    "Proporção": "custom",
}
RATIOS = ["1:1", "3:2", "4:3", "16:9", "Personalizada"]
# Campos visíveis em cada modo.
MODE_FIELDS = {
    "grid": {"rows", "cols"},
    "vertical": {"cols"},
    "horizontal": {"rows"},
    "fixed": {"width", "height"},
    "custom": {"width", "ratio"},
}


class ImageSplitTab(BaseTab):
    TAB_NAME = "Dividir Imagem"
    ICON = "🧩"
    SUBTITLE = "Corte uma imagem em pedaços. GIFs animados continuam animados se a saída for GIF."

    def __init__(self, master, ctx):
        super().__init__(master, ctx)
        self.path: str | None = None
        self.image: Image.Image | None = None
        self._tk_img = None
        self._resized_for = None
        self.scale, self.offset = 1.0, (0, 0)

        self.body.grid_columnconfigure(1, weight=1)
        self.body.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(self.body, fg_color="transparent")
        left.grid(row=0, column=0, sticky="ns", padx=(0, 12))
        primary_button(left, "Dividir imagem", self.run).pack(side="bottom", fill="x", pady=(8, 0))
        side = ctk.CTkScrollableFrame(left, width=270)
        side.pack(side="top", fill="both", expand=True)
        side.grid_columnconfigure(1, weight=1)
        self.side = side
        row = 0

        def label(text, r, bold=False):
            ctk.CTkLabel(side, text=text, anchor="w",
                         font=ctk.CTkFont(weight="bold") if bold else None).grid(row=r, column=0, sticky="w", padx=6, pady=3)

        ctk.CTkButton(side, text="Escolher imagem…", command=lambda: self.browse(IMAGE_TYPES)).grid(
            row=row, column=0, columnspan=3, sticky="ew", padx=6, pady=(6, 2)); row += 1
        self.size_label = ctk.CTkLabel(side, text="Nenhuma imagem", text_color=("gray40", "gray60"))
        self.size_label.grid(row=row, column=0, columnspan=3, pady=(0, 8)); row += 1

        # ---- Como dividir ---- #
        label("Como dividir", row, bold=True); row += 1
        self.mode_var = ctk.StringVar(value="Grade")
        ctk.CTkOptionMenu(side, values=list(MODES), variable=self.mode_var,
                          command=lambda _: self.on_mode()).grid(row=row, column=0, columnspan=3, sticky="ew", padx=6, pady=3)
        row += 1

        self.vars = {
            "rows": ctk.StringVar(value="3"), "cols": ctk.StringVar(value="3"),
            "width": ctk.StringVar(value="256"), "height": ctk.StringVar(value="256"),
            "custom_ratio": ctk.StringVar(), "overlap": ctk.StringVar(value="0"),
            "out_w": ctk.StringVar(value="512"), "out_h": ctk.StringVar(value="512"),
        }
        self.width_auto = ctk.BooleanVar(value=False)
        self.height_auto = ctk.BooleanVar(value=False)
        self.ratio_var = ctk.StringVar(value="1:1")
        self.resize_w = ctk.BooleanVar(value=False)
        self.resize_h = ctk.BooleanVar(value=False)

        self.field_rows: dict[str, list] = {}

        def field(key, text, var, auto_var=None):
            nonlocal row
            lbl = ctk.CTkLabel(side, text=text, anchor="w")
            ent = ctk.CTkEntry(side, textvariable=var, width=80)
            widgets = [(lbl, dict(row=row, column=0, sticky="w", padx=6, pady=3)),
                       (ent, dict(row=row, column=1, sticky="ew", padx=4, pady=3))]
            if auto_var is not None:
                chk = ctk.CTkCheckBox(side, text="Auto", variable=auto_var, width=60,
                                      command=self.update_preview)
                widgets.append((chk, dict(row=row, column=2, padx=(4, 6))))
            self.field_rows[key] = widgets
            row += 1

        field("rows", "Linhas", self.vars["rows"])
        field("cols", "Colunas", self.vars["cols"])
        field("width", "Largura (px)", self.vars["width"], self.width_auto)
        field("height", "Altura (px)", self.vars["height"], self.height_auto)

        ratio_lbl = ctk.CTkLabel(side, text="Proporção", anchor="w")
        ratio_menu = ctk.CTkOptionMenu(side, values=RATIOS, variable=self.ratio_var, width=110,
                                       command=lambda _: self.on_mode())
        self.field_rows["ratio"] = [(ratio_lbl, dict(row=row, column=0, sticky="w", padx=6, pady=3)),
                                    (ratio_menu, dict(row=row, column=1, columnspan=2, sticky="ew", padx=(4, 6), pady=3))]
        row += 1
        custom_lbl = ctk.CTkLabel(side, text="ex.: 21:9", anchor="w", text_color=("gray40", "gray60"))
        custom_entry = ctk.CTkEntry(side, textvariable=self.vars["custom_ratio"])
        self.field_rows["custom_ratio"] = [(custom_lbl, dict(row=row, column=0, sticky="w", padx=6, pady=3)),
                                           (custom_entry, dict(row=row, column=1, columnspan=2, sticky="ew", padx=(4, 6), pady=3))]
        row += 1

        label("Sobreposição (px)", row)
        ctk.CTkEntry(side, textvariable=self.vars["overlap"], width=80).grid(row=row, column=1, sticky="ew", padx=4, pady=3)
        row += 1

        self.result_label = ctk.CTkLabel(side, text="", wraplength=250, justify="left", anchor="w",
                                         font=ctk.CTkFont(size=12, weight="bold"))
        self.result_label.grid(row=row, column=0, columnspan=3, sticky="ew", padx=6, pady=(6, 10)); row += 1

        # ---- Saída ---- #
        label("Saída", row, bold=True); row += 1
        label("Formato", row)
        self.format_var = ctk.StringVar(value="PNG")
        ctk.CTkOptionMenu(side, values=list(OUTPUT_FORMATS), variable=self.format_var, width=110,
                          command=lambda _: self.on_format()).grid(row=row, column=1, columnspan=2, sticky="ew", padx=(4, 6), pady=3)
        row += 1
        self.quality_label = ctk.CTkLabel(side, text="Qualidade: 90", anchor="w")
        self.quality_label.grid(row=row, column=0, sticky="w", padx=6, pady=3)
        self.quality = ctk.CTkSlider(side, from_=1, to=100, number_of_steps=99,
                                     command=lambda v: self.quality_label.configure(text=f"Qualidade: {int(v)}"))
        self.quality.set(90)
        self.quality.grid(row=row, column=1, columnspan=2, sticky="ew", padx=(4, 6))
        row += 1

        for text, flag, key in (("Redim. largura", self.resize_w, "out_w"), ("Redim. altura", self.resize_h, "out_h")):
            ctk.CTkCheckBox(side, text=text, variable=flag, command=self.update_preview).grid(
                row=row, column=0, sticky="w", padx=6, pady=3)
            ctk.CTkEntry(side, textvariable=self.vars[key], width=80).grid(row=row, column=1, sticky="ew", padx=4, pady=3)
            row += 1

        label("Pasta de saída", row); row += 1
        self.out_dir_var = ctk.StringVar()
        ctk.CTkEntry(side, textvariable=self.out_dir_var).grid(row=row, column=0, columnspan=2, sticky="ew", padx=(6, 4), pady=3)
        ctk.CTkButton(side, text="…", width=36, command=self.pick_out_dir).grid(row=row, column=2, padx=(4, 6))
        row += 1
        self.zip_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(side, text="Compactar em ZIP", variable=self.zip_var).grid(
            row=row, column=0, columnspan=3, sticky="w", padx=6, pady=(6, 10)); row += 1

        # ---- Prévia ---- #
        self.canvas = tk.Canvas(self.body, bg="#1e1e1e", highlightthickness=0)
        self.canvas.grid(row=0, column=1, sticky="nsew")
        self.canvas.bind("<Configure>", lambda e: self.update_preview())

        for key in ("rows", "cols", "width", "height", "custom_ratio", "overlap", "out_w", "out_h"):
            self.vars[key].trace_add("write", lambda *_: self.update_preview())
        self.on_mode()
        self.on_format()

    # ---- Leitura dos campos ----------------------------------------------- #
    @property
    def mode(self) -> str:
        return MODES[self.mode_var.get()]

    def _int(self, key) -> int | None:
        text = self.vars[key].get().strip()
        return int(text) if text else None

    def aspect_ratio(self) -> str | None:
        if self.mode != "custom":
            return None
        r = self.ratio_var.get()
        return self.vars["custom_ratio"].get().strip() if r == "Personalizada" else r

    def geometry_kwargs(self) -> dict:
        """Lança ValueError se algum campo numérico for inválido."""
        mode = self.mode
        return dict(
            mode=mode,
            rows=self._int("rows"),
            cols=self._int("cols"),
            width=None if (mode == "fixed" and self.width_auto.get()) else self._int("width"),
            height=None if (mode == "fixed" and self.height_auto.get()) else self._int("height"),
            overlap=self._int("overlap") or 0,
            aspect_ratio=self.aspect_ratio(),
        )

    def output_size(self) -> tuple[int | None, int | None]:
        return (self._int("out_w") if self.resize_w.get() else None,
                self._int("out_h") if self.resize_h.get() else None)

    # ---- Eventos ---------------------------------------------------------- #
    def on_mode(self):
        visible = set(MODE_FIELDS[self.mode])
        if "ratio" in visible and self.ratio_var.get() == "Personalizada":
            visible.add("custom_ratio")
        for key, widgets in self.field_rows.items():
            for w, opts in widgets:
                if key in visible:
                    w.grid(**opts)
                else:
                    w.grid_remove()
        self.update_preview()

    def on_format(self):
        state = "normal" if self.format_var.get() in ("JPEG", "WEBP") else "disabled"
        self.quality.configure(state=state)

    def pick_out_dir(self):
        folder = filedialog.askdirectory(initialdir=self.out_dir_var.get() or self.initial_dir())
        if folder:
            self.out_dir_var.set(folder)

    def load_file(self, path):
        try:
            img = load_image(path)
        except Exception as exc:
            dialogs.error("Erro", f"Não foi possível abrir a imagem:\n{exc}")
            return
        self.path, self.image = path, img
        # Prévia usa o primeiro quadro (GIFs animados).
        self.preview_img = img.convert("RGBA") if img.mode not in ("RGB", "RGBA") else img.copy()
        self._resized_for = None
        frames = getattr(img, "n_frames", 1)
        self.size_label.configure(text=f"{img.width}×{img.height}" + (f" • {frames} quadros" if frames > 1 else ""))
        self.format_var.set(default_format(img))
        self.on_format()
        stem = os.path.splitext(os.path.basename(path))[0]
        self.out_dir_var.set(os.path.join(os.path.dirname(os.path.abspath(path)), f"{stem}_pedacos"))
        self.update_preview()

    # ---- Prévia ----------------------------------------------------------- #
    def update_preview(self):
        c = self.canvas
        c.delete("all")
        cw, ch = c.winfo_width(), c.winfo_height()
        if self.image is None:
            c.create_text(cw // 2, ch // 2, text="Arraste uma imagem para cá", fill="gray60", font=("", 13))
            return
        if cw <= 1 or ch <= 1:
            return
        iw, ih = self.image.width, self.image.height
        self.scale = min(cw / iw, ch / ih) * 0.94
        size = (max(1, int(iw * self.scale)), max(1, int(ih * self.scale)))
        if self._resized_for != size:
            self._tk_img = ImageTk.PhotoImage(self.preview_img.resize(size, Image.Resampling.LANCZOS))
            self._resized_for = size
        ox, oy = (cw - size[0]) // 2, (ch - size[1]) // 2
        c.create_image(ox, oy, anchor="nw", image=self._tk_img)

        try:
            kw = self.geometry_kwargs()
            tile_w, tile_h, rows, cols = compute_tile_geometry(iw, ih, **kw)
        except Exception as exc:  # parâmetros incompletos enquanto o usuário digita
            self.result_label.configure(text=f"⚠ {exc}", text_color="#e67e22")
            return

        overlap = kw["overlap"]
        step_x = tile_w - overlap if overlap > 0 else tile_w
        step_y = tile_h - overlap if overlap > 0 else tile_h
        count = 0
        for r in range(rows):
            for col in range(cols):
                left, top = col * step_x, r * step_y
                right, bottom = min(left + tile_w, iw), min(top + tile_h, ih)
                if right <= left or bottom <= top:
                    continue
                count += 1
                c.create_rectangle(ox + left * self.scale, oy + top * self.scale,
                                   ox + right * self.scale, oy + bottom * self.scale,
                                   outline="#ff4d4d", width=2)

        info = f"{count} pedaços de {tile_w}×{tile_h} px ({cols} col. × {rows} lin.)"
        try:
            out = compute_output_size(tile_w, tile_h, *self.output_size())
            if out:
                info += f"\n→ saída: {out[0]}×{out[1]} px"
        except ValueError:
            pass
        self.result_label.configure(text=info, text_color=("gray10", "gray90"))

    # ---- Execução --------------------------------------------------------- #
    def run(self):
        if not self.path:
            dialogs.error("Erro", "Escolha uma imagem primeiro.")
            return
        try:
            kw = self.geometry_kwargs()
            compute_tile_geometry(self.image.width, self.image.height, **kw)
            out_w, out_h = self.output_size()
            compute_output_size(1, 1, out_w, out_h)
        except Exception as exc:
            dialogs.error("Parâmetros inválidos", str(exc))
            return

        fmt = self.format_var.get()
        zip_path = None
        out_dir = self.out_dir_var.get().strip()
        if self.zip_var.get():
            stem = os.path.splitext(os.path.basename(self.path))[0]
            zip_path = filedialog.asksaveasfilename(initialdir=self.initial_dir(), initialfile=f"{stem}_pedacos.zip",
                                                    defaultextension=".zip", filetypes=[("ZIP", "*.zip")])
            if not zip_path:
                return
        elif not out_dir:
            dialogs.error("Erro", "Escolha a pasta de saída.")
            return

        params = SplitParams(
            input=self.path, output_dir=out_dir, output_width=out_w, output_height=out_h, format=fmt,
            quality=int(self.quality.get()) if fmt in ("JPEG", "WEBP") else None, zip_path=zip_path, **kw)

        def work(job):
            def progress(done, total):
                job.check_cancelled()
                job.progress(done / total, f"Dividindo imagem ({done}/{total})")
            if zip_path:
                # Pedaços soltos vão para uma pasta temporária; só o ZIP fica.
                with tempfile.TemporaryDirectory(prefix="swissft_tiles_") as tmp:
                    params.output_dir = tmp
                    return split_image(params, progress)
            return split_image(params, progress)

        def done(files):
            where = zip_path or out_dir
            dialogs.info("Pronto!", f"{'ZIP salvo' if zip_path else f'{len(files)} pedaços salvos'} em:\n{where}")

        self.runner.run("Dividindo imagem", work, on_success=done)
