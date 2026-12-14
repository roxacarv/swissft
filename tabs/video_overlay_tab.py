"""Texto, balões e emojis sobre o vídeo, com prévia arrastável e margens extras na tela."""
from __future__ import annotations

import copy
import math
import tempfile
import tkinter as tk
from tkinter import colorchooser

import customtkinter as ctk
from PIL import Image, ImageTk

from core.ffmpeg import MediaInfo, extract_frame, probe
from core.timeutil import format_time, parse_time
from core.video_overlay import (
    DEFAULT_FONT, KIND_BALLOON, KIND_BAND, KIND_EMOJI, KIND_LABELS, KIND_TEXT, PICKER_EMOJIS, TAILS, Canvas,
    Overlay, available_fonts, build_args, default_size, emoji_available, overlay_x, overlay_y,
    SNAP_DISTANCE, snap_axis, render_base, render_overlay, rotate_image)
from ui import dialogs
from ui.base_tab import BaseTab, primary_button

SWATCHES = ["#ffffff", "#000000", "#ffe600", "#ff3b30", "#34c759", "#0a84ff", "#ff2d92"]
MARGIN_PRESETS = {
    "Sem margens": (0, 0, 0, 0),
    "Faixa embaixo": (0, 0, 0, 0.18),
    "Faixa em cima": (0, 0.18, 0, 0),
    "Faixas em cima e embaixo": (0, 0.14, 0, 0.14),
    "Moldura": (0.06, 0.06, 0.06, 0.06),
}
SELECT_COLOR = "#3b8ed0"
HANDLE = 6          # meia largura das alças, em pixels da tela
ROT_DIST = 28       # distância da alça de rotação acima da caixa


def _valid_color(value: str) -> bool:
    return len(value) == 7 and value[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in value[1:])


class ColorField(ctk.CTkFrame):
    """Rótulo + cor atual (abre o seletor) + cores rápidas."""

    def __init__(self, master, label: str, variable: ctk.StringVar):
        super().__init__(master, fg_color="transparent")
        self.var = variable
        ctk.CTkLabel(self, text=label, width=58, anchor="w").pack(side="left")
        self.current = ctk.CTkButton(self, text="", width=34, height=24, border_width=2,
                                     border_color=("gray50", "gray60"), command=self.pick)
        self.current.pack(side="left", padx=(0, 6))
        for color in SWATCHES:
            # Quadrados do Tk puro: um CTkButton por cor deixava a aba lenta para abrir.
            swatch = tk.Frame(self, width=18, height=18, bg=color, cursor="hand2",
                              highlightthickness=1, highlightbackground="#808080")
            swatch.pack(side="left", padx=2)
            swatch.bind("<Button-1>", lambda e, c=color: self.var.set(c))
        self.var.trace_add("write", lambda *_: self.sync())
        self.sync()

    def sync(self):
        if _valid_color(self.var.get()):
            self.current.configure(fg_color=self.var.get(), hover_color=self.var.get())

    def pick(self):
        _, hex_color = colorchooser.askcolor(color=self.var.get(), parent=self.winfo_toplevel())
        if hex_color:
            self.var.set(hex_color)


class EmojiPicker(ctk.CTkToplevel):
    """Grade de emojis comuns. Os emojis são desenhados com o mesmo motor da renderização."""

    def __init__(self, parent, on_pick):
        super().__init__(parent)
        self.title("Escolha um emoji")
        self.resizable(False, False)
        self.transient(parent.winfo_toplevel())
        self._images = []
        grid = ctk.CTkFrame(self, fg_color="transparent")
        grid.pack(padx=12, pady=12)
        for i, emoji in enumerate(PICKER_EMOJIS):
            img = render_overlay(Overlay(kind=KIND_EMOJI, text=emoji, size=30, outline=False))
            ctk_img = ctk.CTkImage(img, size=(img.width * 36 // max(img.height, 1), 36))
            self._images.append(ctk_img)
            ctk.CTkButton(grid, text="", image=ctk_img, width=46, height=46, fg_color="transparent",
                          hover_color=("gray75", "gray30"),
                          command=lambda e=emoji: (on_pick(e), self.destroy())).grid(row=i // 12, column=i % 12)
        self.after(100, self.lift)


class VideoOverlayTab(BaseTab):
    TAB_NAME = "Texto e Emojis"
    ICON = "💬"
    SUBTITLE = ("Escreva texto, balões e emojis em cima do vídeo, em qualquer trecho, "
                "e gere um novo vídeo. Arraste, gire e redimensione os elementos na prévia.")

    def __init__(self, master, ctx):
        super().__init__(master, ctx)
        self.info: MediaInfo | None = None
        self.frame: Image.Image | None = None
        self.items: list[Overlay] = []
        self.sel: int | None = None
        self.t = 0.0
        self.drag: dict | None = None
        self.v_snap = ctk.BooleanVar(value=True)
        self.guides: list[tuple[bool, float]] = []  # linhas-guia do ímã: (vertical?, posição no canvas)
        self.loading = False            # true enquanto a interface é preenchida (não regrava o elemento)
        self._frame_job = None
        self._tk_refs: list = []
        self._frame_cache: tuple | None = None
        self._boxes: list[tuple[int, float, float, float, float]] = []
        self._render_cache: dict[tuple, Image.Image] = {}
        self._picker: EmojiPicker | None = None

        self.body.grid_columnconfigure(1, weight=1)
        self.body.grid_rowconfigure(0, weight=1)

        self.margin_vars = {k: ctk.StringVar(value="0") for k in ("top", "bottom", "left", "right")}
        self.margin_color = ctk.StringVar(value="#000000")
        for v in (*self.margin_vars.values(), self.margin_color):
            v.trace_add("write", lambda *_: self.redraw())

        self.build_panel()
        self.build_preview()
        self.fill_props()

    # ------------------------------------------------------------------ UI -- #
    def build_panel(self):
        left = ctk.CTkFrame(self.body, fg_color="transparent", width=330)
        left.grid(row=0, column=0, rowspan=2, sticky="ns", padx=(0, 12))
        left.pack_propagate(False)
        primary_button(left, "Renderizar vídeo", self.render).pack(side="bottom", fill="x", pady=(8, 0))
        panel = ctk.CTkScrollableFrame(left, fg_color="transparent")
        panel.pack(fill="both", expand=True)

        ctk.CTkButton(panel, text="Escolher vídeo…", command=self.browse).pack(fill="x", pady=(0, 4))
        self.info_label = ctk.CTkLabel(panel, text="Nenhum vídeo", text_color=("gray40", "gray60"))
        self.info_label.pack()

        # Margens
        card = self.card(panel, "Tela (aumenta a resolução final)")
        grid = ctk.CTkFrame(card, fg_color="transparent")
        grid.pack(fill="x", padx=10)
        for i, (key, label) in enumerate([("top", "Topo"), ("bottom", "Base"), ("left", "Esq."), ("right", "Dir.")]):
            ctk.CTkLabel(grid, text=label, width=40, anchor="w").grid(row=i // 2, column=(i % 2) * 2, pady=2)
            ctk.CTkEntry(grid, textvariable=self.margin_vars[key], width=64).grid(row=i // 2, column=(i % 2) * 2 + 1,
                                                                                    padx=(0, 10), pady=2)
        ctk.CTkOptionMenu(card, values=list(MARGIN_PRESETS), command=self.apply_margin_preset,
                          variable=ctk.StringVar(value="Atalhos de margem…")).pack(fill="x", padx=10, pady=(4, 2))
        ColorField(card, "Cor", self.margin_color).pack(fill="x", padx=10, pady=(2, 10))

        # Elementos
        card = self.card(panel, "Elementos")
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=10)
        for kind, text in ((KIND_TEXT, "+ Texto"), (KIND_BAND, "+ Faixa"), (KIND_BALLOON, "+ Balão")):
            ctk.CTkButton(row, text=text, width=60, command=lambda k=kind: self.add_item(k)).pack(
                side="left", expand=True, fill="x", padx=2)
        ctk.CTkButton(row, text="+ Emoji", width=60, command=self.pick_emoji).pack(
            side="left", expand=True, fill="x", padx=2)
        self.list_frame = ctk.CTkFrame(card, fg_color="transparent")
        self.list_frame.pack(fill="x", padx=10, pady=6)
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=(0, 10))
        for text, cmd in (("Duplicar", self.duplicate_item), ("Remover", self.remove_item)):
            ctk.CTkButton(row, text=text, fg_color="transparent", border_width=1, text_color=("gray10", "gray90"),
                          command=cmd).pack(side="left", expand=True, fill="x", padx=2)
        ctk.CTkCheckBox(card, text="Ímã nos limites e no meio do vídeo", variable=self.v_snap).pack(
            anchor="w", padx=12, pady=(0, 10))

        # Propriedades do elemento selecionado
        self.props_card = self.card(panel, "Elemento selecionado")
        p = self.props_card
        self.text_box = ctk.CTkTextbox(p, height=64, wrap="word")
        self.text_box.pack(fill="x", padx=10, pady=(0, 6))
        self.text_box.bind("<KeyRelease>", lambda e: self.apply_props())

        self.v_size = ctk.StringVar()
        self.v_font = ctk.StringVar(value=DEFAULT_FONT)
        self.v_color = ctk.StringVar(value="#ffffff")
        self.v_bg = ctk.StringVar(value="#ffffff")
        self.v_tail = ctk.StringVar(value=TAILS[0])
        self.v_outline = ctk.BooleanVar(value=True)
        self.v_start = ctk.StringVar()
        self.v_end = ctk.StringVar()
        self.v_scroll = ctk.BooleanVar(value=False)
        self.v_period = ctk.StringVar(value="6")
        self.v_angle = ctk.StringVar(value="0")
        self.v_opacity = ctk.DoubleVar(value=100)
        self.v_bgop = ctk.DoubleVar(value=60)
        self.v_bwidth = ctk.DoubleVar(value=100)
        for v in (self.v_opacity, self.v_bgop, self.v_bwidth, self.v_angle, self.v_size, self.v_font, self.v_color, self.v_bg, self.v_tail, self.v_outline,
                  self.v_start, self.v_end, self.v_scroll, self.v_period):
            v.trace_add("write", lambda *_: self.apply_props())

        row = ctk.CTkFrame(p, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=2)
        ctk.CTkLabel(row, text="Tamanho", width=58, anchor="w").pack(side="left")
        ctk.CTkEntry(row, textvariable=self.v_size, width=56).pack(side="left", padx=(0, 8))
        ctk.CTkOptionMenu(row, values=available_fonts(), variable=self.v_font, width=130).pack(side="left")
        row = ctk.CTkFrame(p, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=2)
        ctk.CTkLabel(row, text="Rotação", width=58, anchor="w").pack(side="left")
        ctk.CTkEntry(row, textvariable=self.v_angle, width=56).pack(side="left")
        ctk.CTkLabel(row, text="° (ou use as alças na prévia)", text_color=("gray40", "gray60")).pack(side="left", padx=6)
        ColorField(p, "Cor", self.v_color).pack(fill="x", padx=10, pady=2)
        # Opções só de balão: o contêiner fica sempre no lugar e encolhe a zero quando vazio.
        self.balloon_opts = ctk.CTkFrame(p, fg_color="transparent", width=1, height=1)
        self.balloon_opts.pack(fill="x")
        self.bg_field = ColorField(self.balloon_opts, "Fundo", self.v_bg)
        self.bgop_row = self.slider_row(self.balloon_opts, "Opac. fundo", self.v_bgop)
        self.bwidth_row = self.slider_row(self.balloon_opts, "Largura", self.v_bwidth, low=10)
        self.tail_row = ctk.CTkFrame(self.balloon_opts, fg_color="transparent")
        ctk.CTkLabel(self.tail_row, text="Ponta", width=58, anchor="w").pack(side="left")
        ctk.CTkOptionMenu(self.tail_row, values=TAILS, variable=self.v_tail, width=110).pack(side="left")
        self.slider_row(p, "Opacidade", self.v_opacity).pack(fill="x", padx=10, pady=2)
        ctk.CTkCheckBox(p, text="Contorno / borda", variable=self.v_outline).pack(anchor="w", padx=10, pady=4)

        row = ctk.CTkFrame(p, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=2)
        ctk.CTkLabel(row, text="Início", width=40, anchor="w").pack(side="left")
        self.start_entry = ctk.CTkEntry(row, textvariable=self.v_start, width=96)
        self.start_entry.pack(side="left", padx=(0, 8))
        ctk.CTkLabel(row, text="Fim", width=28, anchor="w").pack(side="left")
        self.end_entry = ctk.CTkEntry(row, textvariable=self.v_end, width=96, placeholder_text="até o fim")
        self.end_entry.pack(side="left")
        ctk.CTkButton(p, text="Usar o instante da prévia como início", height=24, fg_color="transparent",
                      border_width=1, text_color=("gray10", "gray90"),
                      command=lambda: self.v_start.set(format_time(self.t))).pack(fill="x", padx=10, pady=(2, 4))

        row = ctk.CTkFrame(p, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=(0, 10))
        ctk.CTkCheckBox(row, text="Rolar (letreiro) a cada", variable=self.v_scroll).pack(side="left")
        ctk.CTkEntry(row, textvariable=self.v_period, width=44).pack(side="left", padx=4)
        ctk.CTkLabel(row, text="s").pack(side="left")

    def build_preview(self):
        self.canvas = tk.Canvas(self.body, bg="#1e1e1e", highlightthickness=0)
        self.canvas.grid(row=0, column=1, sticky="nsew")
        self.canvas.bind("<Configure>", lambda e: self.redraw())
        self.canvas.bind("<Button-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_motion)
        self.canvas.bind("<Motion>", self.on_hover)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)

        bar = ctk.CTkFrame(self.body, fg_color="transparent")
        bar.grid(row=1, column=1, sticky="ew", pady=(8, 0))
        bar.grid_columnconfigure(0, weight=1)
        self.slider = ctk.CTkSlider(bar, from_=0, to=1, command=self.on_slider, state="disabled")
        self.slider.set(0)
        self.slider.grid(row=0, column=0, sticky="ew", padx=(0, 12))
        self.time_label = ctk.CTkLabel(bar, text="00:00:00.000", width=100)
        self.time_label.grid(row=0, column=1)

    @staticmethod
    def slider_row(master, label: str, variable: ctk.DoubleVar, low: int = 0) -> ctk.CTkFrame:
        """Rótulo + controle deslizante de porcentagem (low..100) + valor."""
        row = ctk.CTkFrame(master, fg_color="transparent")
        ctk.CTkLabel(row, text=label, width=74, anchor="w").pack(side="left")
        value = ctk.CTkLabel(row, text="", width=40, anchor="e")
        value.pack(side="right")
        ctk.CTkSlider(row, from_=low, to=100, variable=variable).pack(side="left", fill="x", expand=True)
        variable.trace_add("write", lambda *_: value.configure(text=f"{variable.get():.0f}%"))
        value.configure(text=f"{variable.get():.0f}%")
        return row

    @staticmethod
    def card(master, title: str) -> ctk.CTkFrame:
        card = ctk.CTkFrame(master)
        card.pack(fill="x", pady=6)
        ctk.CTkLabel(card, text=title, font=ctk.CTkFont(size=13, weight="bold"), anchor="w").pack(
            fill="x", padx=10, pady=(8, 4))
        return card

    # ------------------------------------------------------------ Arquivo -- #
    def load_file(self, path):
        try:
            info = probe(path)
            if not info.has_video:
                raise ValueError("o arquivo não contém vídeo")
            frame = extract_frame(path, at=0.0)
        except Exception as exc:
            dialogs.error("Erro", f"Não foi possível abrir o vídeo:\n{exc}")
            return
        self.info, self.frame, self.t = info, frame, 0.0
        self._frame_cache = None
        self.info_label.configure(text=f"{info.width}×{info.height}" +
                                  (f"  •  {format_time(info.duration)}" if info.duration else ""))
        if info.duration:
            self.slider.configure(state="normal", to=info.duration)
        else:
            self.slider.configure(state="disabled")
        self.slider.set(0)
        self.time_label.configure(text=format_time(0))
        self.redraw()

    def on_slider(self, value):
        self.t = float(value)
        self.time_label.configure(text=format_time(self.t))
        self.redraw()  # atualiza já o que depende do tempo (letreiros, intervalos)
        if self._frame_job:
            self.after_cancel(self._frame_job)
        self._frame_job = self.after(250, self.fetch_frame)  # o quadro novo só vem quando o slider para

    def fetch_frame(self):
        self._frame_job = None
        if not self.info:
            return
        try:
            self.frame = extract_frame(self.info.path, at=self.t)
        except Exception:  # noqa: BLE001 — mantém o quadro anterior na prévia
            return
        self.redraw()

    # ------------------------------------------------------------ Estado --- #
    def margins(self) -> Canvas:
        def value(key):
            try:
                return max(0, int(self.margin_vars[key].get() or 0))
            except ValueError:
                return 0
        return Canvas(left=value("left"), top=value("top"), right=value("right"), bottom=value("bottom"),
                      color=self.margin_color.get() if _valid_color(self.margin_color.get()) else "#000000")

    def canvas_size(self) -> tuple[int, int]:
        return self.margins().size_for(self.info) if self.info else (0, 0)

    def apply_margin_preset(self, name: str):
        if not self.info:
            return
        left, top, right, bottom = MARGIN_PRESETS[name]
        h = self.info.height
        for key, frac in zip(("left", "top", "right", "bottom"), (left, top, right, bottom)):
            self.margin_vars[key].set(str(round(h * frac / 2) * 2))

    def current(self) -> Overlay | None:
        return self.items[self.sel] if self.sel is not None and self.sel < len(self.items) else None

    # --------------------------------------------------------- Elementos ---- #
    def add_item(self, kind: str, text: str | None = None):
        if not self.info:
            dialogs.error("Erro", "Escolha um vídeo primeiro.")
            return
        cv = self.margins()
        cw, ch = cv.size_for(self.info)
        ov = Overlay(kind=kind, size=default_size(ch, kind))
        ov.text = text or {KIND_TEXT: "Seu texto aqui", KIND_BALLOON: "Olá!", KIND_EMOJI: "😀",
                           KIND_BAND: "Texto da faixa"}[kind]
        if kind == KIND_BAND:
            ov.size = default_size(ch, KIND_TEXT) * 4 // 5
            ov.bg, ov.bg_opacity, ov.outline = "#000000", 0.6, False
        if kind == KIND_BALLOON:
            ov.color = "#000000"
        if kind == KIND_EMOJI:
            ov.outline = False
        # Com margem, o elemento nasce dentro da faixa (embaixo tem preferência).
        if cv.bottom:
            ov.cy = 1 - cv.bottom / 2 / ch
        elif cv.top:
            ov.cy = cv.top / 2 / ch
        if kind == KIND_BAND:  # a faixa nasce sobre a imagem, perto da base do vídeo
            ov.cy = (cv.top + self.info.height * 0.88) / ch
        self.items.append(ov)
        self.select(len(self.items) - 1)

    def pick_emoji(self):
        if not self.info:
            dialogs.error("Erro", "Escolha um vídeo primeiro.")
            return
        if not emoji_available():
            dialogs.warning("Emojis", "Nenhuma fonte de emojis coloridos foi encontrada neste sistema "
                                      "(no Linux, instale o pacote fonts-noto-color-emoji).")
            return
        if self._picker is not None and self._picker.winfo_exists():
            self._picker.lift()
            return
        self._picker = EmojiPicker(self, lambda e: self.add_item(KIND_EMOJI, e))

    def duplicate_item(self):
        ov = self.current()
        if ov:
            clone = copy.copy(ov)
            clone.cx, clone.cy = min(1, ov.cx + 0.04), min(1, ov.cy + 0.04)
            self.items.append(clone)
            self.select(len(self.items) - 1)

    def remove_item(self):
        if self.sel is not None and self.current():
            del self.items[self.sel]
            self.select(min(self.sel, len(self.items) - 1) if self.items else None)

    def select(self, index: int | None):
        self.sel = index
        self.refresh_list()
        self.fill_props()
        self.redraw()

    def refresh_list(self):
        for child in self.list_frame.winfo_children():
            child.destroy()
        if not self.items:
            ctk.CTkLabel(self.list_frame, text="Nenhum elemento ainda.", text_color=("gray40", "gray60")).pack(anchor="w")
        for i, ov in enumerate(self.items):
            label = f"{i + 1}. {KIND_LABELS[ov.kind]}"
            if ov.kind != KIND_EMOJI:
                label += ": " + ov.text.replace("\n", " ")[:18]
            selected = i == self.sel
            ctk.CTkButton(self.list_frame, text=label, anchor="w", height=26,
                          fg_color=SELECT_COLOR if selected else "transparent",
                          text_color="white" if selected else ("gray10", "gray90"),
                          hover_color=("gray75", "gray30") if not selected else SELECT_COLOR,
                          command=lambda i=i: self.select(i)).pack(fill="x", pady=1)

    def fill_props(self):
        """Copia o elemento selecionado para os campos."""
        ov = self.current()
        self.loading = True
        try:
            if ov:
                self.text_box.configure(state="normal")
                self.text_box.delete("1.0", "end")
                self.text_box.insert("1.0", ov.text)
                self.v_size.set(str(ov.size))
                self.v_angle.set(f"{ov.angle:g}")
                self.v_font.set(ov.font)
                self.v_color.set(ov.color)
                self.v_bg.set(ov.bg)
                self.v_tail.set(ov.tail)
                self.v_outline.set(ov.outline)
                self.v_opacity.set(round(ov.opacity * 100))
                self.v_bgop.set(round(ov.bg_opacity * 100))
                self.v_bwidth.set(round(ov.band_width * 100))
                self.v_start.set(format_time(ov.start))
                self.v_end.set(format_time(ov.end) if ov.end is not None else "")
                self.v_scroll.set(ov.scroll)
                self.v_period.set(f"{ov.scroll_secs:g}")
            else:
                self.text_box.delete("1.0", "end")
                self.text_box.configure(state="disabled")
        finally:
            self.loading = False
        kind = ov.kind if ov else None
        shown = {KIND_BALLOON: [self.bg_field, self.tail_row],
                 KIND_BAND: [self.bg_field, self.bgop_row, self.bwidth_row]}.get(kind, [])
        for widget in (self.bg_field, self.tail_row, self.bgop_row, self.bwidth_row):
            widget.pack_forget()
        for widget in shown:
            widget.pack(fill="x", padx=10, pady=2)

    def apply_props(self):
        """Copia os campos para o elemento selecionado."""
        ov = self.current()
        if self.loading or not ov:
            return
        ov.text = self.text_box.get("1.0", "end-1c")
        try:
            ov.size = max(4, min(1000, int(self.v_size.get())))
        except ValueError:
            pass
        try:
            ov.angle = float(self.v_angle.get().replace(",", ".")) % 360
        except ValueError:
            pass
        ov.font = self.v_font.get()
        if _valid_color(self.v_color.get()):
            ov.color = self.v_color.get()
        if _valid_color(self.v_bg.get()):
            ov.bg = self.v_bg.get()
        ov.tail = self.v_tail.get()
        ov.outline = self.v_outline.get()
        ov.opacity = min(1.0, max(0.0, self.v_opacity.get() / 100))
        ov.bg_opacity = min(1.0, max(0.0, self.v_bgop.get() / 100))
        ov.band_width = min(1.0, max(0.1, self.v_bwidth.get() / 100))
        ov.scroll = self.v_scroll.get()
        try:
            ov.scroll_secs = max(0.5, float(self.v_period.get().replace(",", ".")))
        except ValueError:
            pass
        ov.start = self.read_time(self.start_entry, self.v_start.get(), ov.start)
        end = self.read_time(self.end_entry, self.v_end.get(), ov.end, allow_blank=True)
        ov.end = end if end is None or end > ov.start else ov.end
        self.refresh_list()
        self.redraw()

    @staticmethod
    def read_time(entry: ctk.CTkEntry, text: str, fallback, allow_blank=False):
        """Lê hh:mm:ss.mmm; marca o campo em vermelho e mantém o valor anterior se for inválido."""
        if allow_blank and not text.strip():
            value = None
        else:
            try:
                value = parse_time(text)
            except ValueError:
                entry.configure(border_color="#c0392b")
                return fallback
        entry.configure(border_color=ctk.ThemeManager.theme["CTkEntry"]["border_color"])
        return value

    # ------------------------------------------------------------ Desenho --- #
    def base_image(self, ov: Overlay) -> Image.Image:
        """Desenho sem rotação (em cache); as alças usam o tamanho dele."""
        cw = self.canvas_size()[0]
        key = (ov.render_key(), cw if ov.kind == KIND_BAND else 0)
        if key not in self._render_cache:
            if len(self._render_cache) > 64:
                self._render_cache.clear()
            self._render_cache[key] = render_base(ov, cw)
        return self._render_cache[key]

    def overlay_image(self, ov: Overlay) -> Image.Image:
        return rotate_image(self.base_image(ov), ov.angle)

    def redraw(self):
        c = self.canvas
        c.delete("all")
        self._tk_refs = []
        self._boxes = []
        cw, ch = c.winfo_width(), c.winfo_height()
        if not self.info or not self.frame:
            c.create_text(cw // 2, ch // 2, text="Arraste um vídeo para cá", fill="gray60", font=("", 13))
            return
        if cw <= 1 or ch <= 1:
            return
        cv = self.margins()
        W, H = cv.size_for(self.info)
        s = min(cw / W, ch / H) * 0.96
        ox, oy = (cw - W * s) / 2, (ch - H * s) / 2
        self.view = (ox, oy, s, W, H)

        c.create_rectangle(ox, oy, ox + W * s, oy + H * s, fill=cv.color, outline="")
        size = (max(1, round(self.info.width * s)), max(1, round(self.info.height * s)))
        if not self._frame_cache or self._frame_cache[0] != (id(self.frame), size):
            self._frame_cache = ((id(self.frame), size), ImageTk.PhotoImage(self.frame.resize(size, Image.Resampling.BILINEAR)))
        self._tk_refs.append(self._frame_cache[1])
        c.create_image(ox + cv.left * s, oy + cv.top * s, anchor="nw", image=self._frame_cache[1])

        for i, ov in enumerate(self.items):
            selected = i == self.sel
            if not (selected or ov.active_at(self.t)) or not ov.text.strip():
                continue
            img = self.overlay_image(ov)
            x = overlay_x(ov, img.width, W, self.t)
            y = overlay_y(ov, img.height, H)
            scaled = (max(1, round(img.width * s)), max(1, round(img.height * s)))
            photo = ImageTk.PhotoImage(img.resize(scaled, Image.Resampling.BILINEAR))
            self._tk_refs.append(photo)
            px, py = ox + x * s, oy + y * s
            c.create_image(px, py, anchor="nw", image=photo)
            base = self.base_image(ov)
            geo = (i, px + scaled[0] / 2, py + scaled[1] / 2, base.width * s / 2, base.height * s / 2, ov.angle)
            self._boxes.append(geo)
            if selected:
                outside = not ov.active_at(self.t)
                corners = [self.local_to_screen(geo, dx, dy) for dx, dy in
                           ((-1, -1), (1, -1), (1, 1), (-1, 1))]
                c.create_polygon(*[v for pt in corners for v in pt], outline=SELECT_COLOR, fill="", width=2,
                                 dash=(4, 3) if outside else None)
                top = self.local_to_screen(geo, 0, -1)
                rot = self.rot_handle(geo)
                c.create_line(*top, *rot, fill=SELECT_COLOR, width=2)
                c.create_oval(rot[0] - HANDLE, rot[1] - HANDLE, rot[0] + HANDLE, rot[1] + HANDLE,
                              fill="white", outline=SELECT_COLOR, width=2)
                for hx, hy in corners:
                    c.create_rectangle(hx - HANDLE + 1, hy - HANDLE + 1, hx + HANDLE - 1, hy + HANDLE - 1,
                                       fill="white", outline=SELECT_COLOR, width=2)
                if outside:
                    c.create_text(px, py - 4, anchor="sw", fill="#ffd60a", text="fora do intervalo neste instante")
        # Borda da tela final (útil quando a cor da margem é parecida com o fundo da janela).
        c.create_rectangle(ox, oy, ox + W * s, oy + H * s, outline="#555555")
        for vertical, pos in self.guides:
            if vertical:
                c.create_line(ox + pos * s, oy, ox + pos * s, oy + H * s, fill="#ff2dd0", width=2)
            else:
                c.create_line(ox, oy + pos * s, ox + W * s, oy + pos * s, fill="#ff2dd0", width=2)

    # -------------------------------------------------------------- Mouse --- #
    @staticmethod
    def local_to_screen(geo, fx: float, fy: float) -> tuple[float, float]:
        """Ponto da caixa sem rotação (fx, fy em -1..1, y para baixo) na tela, já girado."""
        _, cx, cy, hw, hh, angle = geo
        a = math.radians(angle)
        dx, dy = fx * hw, fy * hh
        return cx + dx * math.cos(a) + dy * math.sin(a), cy - dx * math.sin(a) + dy * math.cos(a)

    @classmethod
    def bounds_half(cls, geo) -> tuple[float, float]:
        """Meias dimensões da caixa (já girada) que envolve o elemento na tela."""
        pts = [cls.local_to_screen(geo, fx, fy) for fx, fy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return (max(xs) - min(xs)) / 2, (max(ys) - min(ys)) / 2

    def rot_handle(self, geo) -> tuple[float, float]:
        top = self.local_to_screen(geo, 0, -1)
        a = math.radians(geo[5])
        return top[0] - ROT_DIST * math.sin(a), top[1] - ROT_DIST * math.cos(a)

    @staticmethod
    def inside(geo, mx: float, my: float) -> bool:
        _, cx, cy, hw, hh, angle = geo
        a = math.radians(angle)
        vx, vy = mx - cx, my - cy
        return abs(vx * math.cos(a) - vy * math.sin(a)) <= hw and abs(vx * math.sin(a) + vy * math.cos(a)) <= hh

    def hit_test(self, mx: float, my: float):
        """Retorna ("rotate"|"resize"|"move", geo) ou None. As alças só existem no elemento selecionado."""
        geo = next((g for g in self._boxes if g[0] == self.sel), None)
        if geo:
            rx, ry = self.rot_handle(geo)
            if math.hypot(mx - rx, my - ry) <= HANDLE + 4:
                return "rotate", geo
            for fx, fy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                hx, hy = self.local_to_screen(geo, fx, fy)
                if abs(mx - hx) <= HANDLE + 3 and abs(my - hy) <= HANDLE + 3:
                    return "resize", geo
        hit = next((g for g in reversed(self._boxes) if self.inside(g, mx, my)), None)
        return ("move", hit) if hit else None

    def on_hover(self, event):
        if not self.drag:
            hit = self.hit_test(event.x, event.y)
            self.canvas.configure(cursor={"rotate": "exchange", "resize": "sizing", "move": "fleur"}.get(
                hit[0] if hit else None, "arrow"))

    def on_press(self, event):
        hit = self.hit_test(event.x, event.y)
        if not hit:
            self.drag = None
            if self.sel is not None:
                self.select(None)
            return
        mode, geo = hit
        if geo[0] != self.sel:
            self.select(geo[0])
        ov = self.items[geo[0]]
        self.drag = {"mode": mode, "mx": event.x, "my": event.y, "cx": ov.cx, "cy": ov.cy, "size": ov.size,
                     "center": (geo[1], geo[2]),
                     "dist": max(1.0, math.hypot(event.x - geo[1], event.y - geo[2]))}

    def on_release(self, _event):
        self.drag = None
        if self.guides:
            self.guides = []
            self.redraw()

    def snap_targets(self):
        """Limites e meio do vídeo (e do canvas inteiro, se houver margens), em pixels do canvas."""
        canvas, info = self.margins(), self.info
        W, H = canvas.size_for(info)

        def axis(lo, size, total):
            return sorted({lo, lo + size / 2, lo + size, 0, total / 2, total})
        return axis(canvas.left, info.width, W), axis(canvas.top, info.height, H)

    def on_motion(self, event):
        ov = self.current()
        if not self.drag or not ov:
            return
        d = self.drag
        _, _, s, W, H = self.view
        mode = d["mode"]
        if mode == "move":
            cx = d["cx"] + (event.x - d["mx"]) / s / W
            cy = d["cy"] + (event.y - d["my"]) / s / H
            self.guides = []
            geo = next((g for g in self._boxes if g[0] == self.sel), None)
            if self.v_snap.get() and not event.state & 0x4 and geo:  # Ctrl ignora o ímã
                hx, hy = self.bounds_half(geo)
                tx, ty = self.snap_targets()
                threshold = SNAP_DISTANCE / s
                if not ov.scroll:
                    hit = snap_axis(cx * W, hx / s, tx, threshold)
                    if hit:
                        cx = hit[0] / W
                        self.guides.append((True, hit[1]))
                hit = snap_axis(cy * H, hy / s, ty, threshold)
                if hit:
                    cy = hit[0] / H
                    self.guides.append((False, hit[1]))
            if not ov.scroll:  # o letreiro só muda de altura
                ov.cx = min(1.0, max(0.0, cx))
            ov.cy = min(1.0, max(0.0, cy))
        elif mode == "resize":  # a distância ao centro dá o fator, qualquer que seja a rotação
            dist = math.hypot(event.x - d["center"][0], event.y - d["center"][1])
            ov.size = max(8, min(1000, round(d["size"] * dist / d["dist"])))
        else:
            vx, vy = event.x - d["center"][0], event.y - d["center"][1]
            angle = math.degrees(math.atan2(-vx, -vy)) % 360
            if event.state & 0x1:  # Shift: de 15 em 15 graus
                angle = round(angle / 15) * 15 % 360
            ov.angle = angle
        if mode != "move":
            self.loading = True
            try:
                self.v_size.set(str(ov.size))
                self.v_angle.set(f"{ov.angle:.0f}")
            finally:
                self.loading = False
        self.redraw()

    # ---------------------------------------------------------- Renderizar -- #
    def render(self):
        if not self.info:
            dialogs.error("Erro", "Escolha um vídeo primeiro.")
            return
        overlays = [copy.copy(o) for o in self.items if o.text.strip()]
        canvas = self.margins()
        if not overlays and not (canvas.left or canvas.top or canvas.right or canvas.bottom):
            dialogs.error("Erro", "Adicione pelo menos um elemento (ou margens) antes de renderizar.")
            return
        out = self.ask_save_file(".mp4", [("MP4", "*.mp4")], source=self.info.path, suffix="_editado")
        if not out:
            return
        info, duration = self.info, self.info.duration

        def work(job):
            with tempfile.TemporaryDirectory(prefix="swissft_overlay_") as tmp:
                job.ffmpeg(build_args(info, canvas, overlays, tmp, out), duration)

        self.runner.run("Renderizando vídeo", work,
                        on_success=lambda _: dialogs.info("Pronto!", f"Vídeo salvo em:\n{out}"))
