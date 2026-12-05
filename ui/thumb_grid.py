"""Grade de miniaturas clicáveis com seleção ordenada (ordem dos cliques)."""
from __future__ import annotations

from typing import Callable

import customtkinter as ctk
from PIL import Image

CELL = (130, 170)
THUMB = (115, 130)
SELECTED = "#3b8ed0"


class ThumbGrid(ctk.CTkScrollableFrame):
    def __init__(self, master, columns: int = 5, on_change: Callable[[list[int]], None] | None = None,
                 on_open: Callable[[int], None] | None = None, **kw):
        super().__init__(master, **kw)
        self.columns = columns
        self.on_change = on_change
        self.on_open = on_open
        self.selected: list[int] = []
        self._cells: list[ctk.CTkFrame] = []
        self._images: list[ctk.CTkImage] = []

    def clear(self):
        for w in self.winfo_children():
            w.destroy()
        self._cells, self._images, self.selected = [], [], []
        self._notify()

    def add(self, image: Image.Image, caption: str):
        i = len(self._cells)
        thumb = image.copy()
        thumb.thumbnail(THUMB)
        cimg = ctk.CTkImage(light_image=thumb, dark_image=thumb, size=thumb.size)
        self._images.append(cimg)

        cell = ctk.CTkFrame(self, width=CELL[0], height=CELL[1], border_width=3)
        cell.configure(border_color=cell.cget("fg_color"))
        cell.grid(row=i // self.columns, column=i % self.columns, padx=6, pady=6)
        cell.grid_propagate(False)
        cell.pack_propagate(False)
        pic = ctk.CTkLabel(cell, image=cimg, text="")
        pic.pack(expand=True, fill="both", padx=6, pady=(6, 0))
        cap = ctk.CTkLabel(cell, text=caption, font=ctk.CTkFont(size=11))
        cap.pack(pady=(0, 4))
        for w in (cell, pic, cap):
            w.bind("<Button-1>", lambda e, i=i: self.toggle(i))
            if self.on_open:
                w.bind("<Double-Button-1>", lambda e, i=i: self.on_open(i))
        self._cells.append(cell)

    def toggle(self, i: int):
        if i in self.selected:
            self.selected.remove(i)
        else:
            self.selected.append(i)
        self._paint(i)
        self._notify()

    def select_all(self):
        all_selected = len(self.selected) == len(self._cells)
        self.selected = [] if all_selected else list(range(len(self._cells)))
        for i in range(len(self._cells)):
            self._paint(i)
        self._notify()

    def _paint(self, i: int):
        cell = self._cells[i]
        cell.configure(border_color=SELECTED if i in self.selected else cell.cget("fg_color"))

    def _notify(self):
        if self.on_change:
            self.on_change(list(self.selected))
