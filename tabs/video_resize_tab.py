"""Cortar (crop) vídeo arrastando um retângulo sobre um quadro de prévia."""
from __future__ import annotations

import tkinter as tk

import customtkinter as ctk
from PIL import Image, ImageTk

from core.ffmpeg import H264_ARGS, MediaInfo, extract_frame, mp4_audio_args, probe
from ui import dialogs
from ui.base_tab import BaseTab, primary_button

ASPECTS = {"Livre": None, "1:1": (1, 1), "9:16": (9, 16), "16:9": (16, 9), "4:5": (4, 5)}
HANDLE_PX = 12
MIN_SIZE = 16
CURSORS = {
    "n": "top_side", "s": "bottom_side", "e": "right_side", "w": "left_side",
    "nw": "top_left_corner", "ne": "top_right_corner", "sw": "bottom_left_corner",
    "se": "bottom_right_corner", "move": "fleur", None: "arrow",
}


class VideoResizeTab(BaseTab):
    TAB_NAME = "Redimensionar (Crop)"
    ICON = "🔲"
    SUBTITLE = "Arraste o retângulo (ou suas bordas) para escolher a área que fica no vídeo."

    def __init__(self, master, ctx):
        super().__init__(master, ctx)
        self.info: MediaInfo | None = None
        self.frame: Image.Image | None = None
        self.scale = 1.0
        self.offset = (0, 0)
        self.drag: dict | None = None
        self._tk_img = None
        self._resized_for: tuple | None = None

        self.vars = {k: ctk.StringVar(value="0") for k in ("w", "h", "x", "y")}
        for v in self.vars.values():
            v.trace_add("write", lambda *_: self.redraw())

        self.body.grid_columnconfigure(1, weight=1)
        self.body.grid_rowconfigure(0, weight=1)

        # Controles (esquerda)
        side = ctk.CTkFrame(self.body, width=230)
        side.grid(row=0, column=0, sticky="ns", padx=(0, 12))
        ctk.CTkButton(side, text="Escolher vídeo…", command=self.browse).pack(fill="x", padx=12, pady=(12, 4))
        self.info_label = ctk.CTkLabel(side, text="Nenhum vídeo", text_color=("gray40", "gray60"))
        self.info_label.pack(padx=12)

        ctk.CTkLabel(side, text="Proporção", font=ctk.CTkFont(weight="bold"), anchor="w").pack(fill="x", padx=12, pady=(12, 0))
        self.aspect_var = ctk.StringVar(value="Livre")
        ctk.CTkOptionMenu(side, values=list(ASPECTS), variable=self.aspect_var,
                          command=lambda _: self.apply_aspect()).pack(fill="x", padx=12, pady=4)

        fields = ctk.CTkFrame(side, fg_color="transparent")
        fields.pack(fill="x", padx=12, pady=8)
        for row, (key, label) in enumerate([("w", "Largura"), ("h", "Altura"), ("x", "X"), ("y", "Y")]):
            ctk.CTkLabel(fields, text=label, anchor="w").grid(row=row, column=0, sticky="w", pady=2)
            ctk.CTkEntry(fields, textvariable=self.vars[key], width=90).grid(row=row, column=1, sticky="e", pady=2)
        fields.grid_columnconfigure(0, weight=1)

        ctk.CTkButton(side, text="Centralizar", command=self.center).pack(fill="x", padx=12, pady=4)
        ctk.CTkButton(side, text="Vídeo inteiro", fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.select_all).pack(fill="x", padx=12, pady=4)
        primary_button(side, "Cortar e salvar", self.process).pack(side="bottom", fill="x", padx=12, pady=12)

        # Prévia (direita)
        self.canvas = tk.Canvas(self.body, bg="#1e1e1e", highlightthickness=0)
        self.canvas.grid(row=0, column=1, sticky="nsew")
        self.canvas.bind("<Configure>", lambda e: self.redraw())
        self.canvas.bind("<Button-1>", self.start_drag)
        self.canvas.bind("<B1-Motion>", self.do_drag)
        self.canvas.bind("<ButtonRelease-1>", self.stop_drag)
        self.canvas.bind("<Motion>", self.update_cursor)
        self.redraw()

    # ---- Estado ----------------------------------------------------------- #
    def rect(self) -> tuple[int, int, int, int] | None:
        try:
            return tuple(int(self.vars[k].get()) for k in ("x", "y", "w", "h"))
        except ValueError:
            return None

    def set_rect(self, x, y, w, h):
        for k, v in zip(("x", "y", "w", "h"), (x, y, w, h)):
            if self.vars[k].get() != str(int(v)):
                self.vars[k].set(str(int(v)))

    def load_file(self, path):
        try:
            info = probe(path)
            if not info.has_video:
                raise ValueError("o arquivo não contém vídeo")
            frame = extract_frame(path, at=min(1.0, (info.duration or 2) / 2))
        except Exception as exc:
            dialogs.error("Erro", f"Não foi possível abrir o vídeo:\n{exc}")
            return
        # Usa as dimensões do quadro decodificado: já considera a rotação do arquivo,
        # igual ao que o filtro crop do ffmpeg vai enxergar.
        self.info, self.frame = info, frame
        self._resized_for = None
        self.info_label.configure(text=f"{frame.width}×{frame.height}")
        self.select_all()
        self.apply_aspect()

    @property
    def video_size(self) -> tuple[int, int]:
        return (self.frame.width, self.frame.height) if self.frame else (0, 0)

    def select_all(self):
        if self.frame:
            self.aspect_var.set("Livre")
            self.set_rect(0, 0, *self.video_size)

    def center(self):
        r = self.rect()
        if self.frame and r:
            vw, vh = self.video_size
            self.set_rect(max(0, (vw - r[2]) // 2), max(0, (vh - r[3]) // 2), r[2], r[3])

    def apply_aspect(self):
        ratio = ASPECTS.get(self.aspect_var.get())
        if not self.frame or not ratio:
            return
        vw, vh = self.video_size
        w = vw
        h = int(w * ratio[1] / ratio[0])
        if h > vh:
            h = vh
            w = int(h * ratio[0] / ratio[1])
        self.set_rect((vw - w) // 2, (vh - h) // 2, w, h)

    # ---- Desenho ---------------------------------------------------------- #
    def redraw(self):
        c = self.canvas
        c.delete("all")
        cw, ch = c.winfo_width(), c.winfo_height()
        if not self.frame:
            c.create_text(cw // 2, ch // 2, text="Arraste um vídeo para cá", fill="gray60", font=("", 13))
            return
        if cw <= 1 or ch <= 1:
            return
        vw, vh = self.video_size
        self.scale = min(cw / vw, ch / vh) * 0.92
        size = (max(1, int(vw * self.scale)), max(1, int(vh * self.scale)))
        if self._resized_for != size:  # só redimensiona a imagem quando o canvas muda
            self._tk_img = ImageTk.PhotoImage(self.frame.resize(size, Image.Resampling.LANCZOS))
            self._resized_for = size
        self.offset = ((cw - size[0]) // 2, (ch - size[1]) // 2)
        c.create_image(*self.offset, anchor="nw", image=self._tk_img)

        r = self.rect()
        if not r:
            return
        x0, y0 = self.to_canvas(r[0], r[1])
        x1, y1 = self.to_canvas(r[0] + r[2], r[1] + r[3])
        ix0, iy0 = self.offset
        ix1, iy1 = ix0 + size[0], iy0 + size[1]
        # Escurece a área que será descartada.
        for box in ((ix0, iy0, ix1, y0), (ix0, y1, ix1, iy1), (ix0, y0, x0, y1), (x1, y0, ix1, y1)):
            c.create_rectangle(*box, fill="black", stipple="gray50", width=0)
        c.create_rectangle(x0, y0, x1, y1, outline="#3b8ed0", width=2)
        for hx, hy in ((x0, y0), (x1, y0), (x0, y1), (x1, y1)):
            c.create_rectangle(hx - 4, hy - 4, hx + 4, hy + 4, fill="#3b8ed0", outline="white")
        c.create_text(x0 + 6, y0 + 6, text=f"{r[2]}×{r[3]}", fill="white", anchor="nw")

    def to_canvas(self, x, y):
        return self.offset[0] + x * self.scale, self.offset[1] + y * self.scale

    # ---- Mouse ------------------------------------------------------------ #
    def hit_test(self, mx, my):
        r = self.rect()
        if not self.frame or not r:
            return None
        x0, y0 = self.to_canvas(r[0], r[1])
        x1, y1 = self.to_canvas(r[0] + r[2], r[1] + r[3])
        n, s = abs(my - y0) < HANDLE_PX, abs(my - y1) < HANDLE_PX
        w, e = abs(mx - x0) < HANDLE_PX, abs(mx - x1) < HANDLE_PX
        inside_x, inside_y = x0 - HANDLE_PX < mx < x1 + HANDLE_PX, y0 - HANDLE_PX < my < y1 + HANDLE_PX
        mode = ("n" if n and inside_x else "s" if s and inside_x else "") + \
               ("w" if w and inside_y else "e" if e and inside_y else "")
        if mode:
            return mode
        return "move" if x0 < mx < x1 and y0 < my < y1 else None

    def update_cursor(self, event):
        if not self.drag:
            self.canvas.configure(cursor=CURSORS.get(self.hit_test(event.x, event.y), "arrow"))

    def start_drag(self, event):
        mode = self.hit_test(event.x, event.y)
        r = self.rect()
        self.drag = {"mode": mode, "mx": event.x, "my": event.y, "rect": r} if mode and r else None

    def do_drag(self, event):
        if not self.drag:
            return
        vw, vh = self.video_size
        x, y, w, h = self.drag["rect"]
        dx = int((event.x - self.drag["mx"]) / self.scale)
        dy = int((event.y - self.drag["my"]) / self.scale)
        mode = self.drag["mode"]
        if mode == "move":
            x = max(0, min(x + dx, vw - w))
            y = max(0, min(y + dy, vh - h))
        else:
            right, bottom = x + w, y + h
            if "w" in mode:
                x = max(0, min(x + dx, right - MIN_SIZE))
            if "e" in mode:
                right = max(x + MIN_SIZE, min(right + dx, vw))
            if "n" in mode:
                y = max(0, min(y + dy, bottom - MIN_SIZE))
            if "s" in mode:
                bottom = max(y + MIN_SIZE, min(bottom + dy, vh))
            w, h = right - x, bottom - y
            self.aspect_var.set("Livre")
        self.set_rect(x, y, w, h)

    def stop_drag(self, event):
        self.drag = None
        self.update_cursor(event)

    # ---- Processamento ---------------------------------------------------- #
    def process(self):
        if not self.info:
            dialogs.error("Erro", "Escolha um vídeo primeiro.")
            return
        r = self.rect()
        if not r or r[2] <= 0 or r[3] <= 0:
            dialogs.error("Erro", "Valores de corte inválidos.")
            return
        x, y, w, h = r
        vw, vh = self.video_size
        if x < 0 or y < 0 or x + w > vw or y + h > vh:
            dialogs.error("Erro", f"A área de corte sai do vídeo ({vw}×{vh}).")
            return
        w -= w % 2  # H.264/yuv420p exige dimensões pares
        h -= h % 2
        out = self.ask_save_file(".mp4", [("MP4", "*.mp4")], source=self.info.path, suffix="_cortado")
        if not out:
            return
        args = ["-i", self.info.path, "-map", "0:v:0", "-map", "0:a?", "-vf", f"crop={w}:{h}:{x}:{y}",
                *H264_ARGS, *mp4_audio_args(self.info), "-movflags", "+faststart", out]
        duration = self.info.duration
        self.runner.run("Cortando vídeo", lambda job: job.ffmpeg(args, duration),
                        on_success=lambda _: dialogs.info("Pronto!", f"Vídeo salvo em:\n{out}"))
