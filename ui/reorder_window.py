"""Janela genérica para reordenar/remover itens com miniatura antes de exportar.

Usada por "Vídeo -> Imagens" (quadros) e "Dividir PDF" (páginas).
"""
from __future__ import annotations

from typing import Callable

import customtkinter as ctk
from PIL import Image

THUMB = (90, 90)


class ReorderWindow(ctk.CTkToplevel):
    def __init__(self, parent, title: str, items: list, thumbnail: Callable[[object], Image.Image],
                 label: Callable[[object], str], actions: list[tuple[str, Callable[[list, "ReorderWindow"], None]]]):
        """`actions` é uma lista de (texto do botão, callback(itens_na_ordem, janela))."""
        super().__init__(parent)
        self.title(title)
        self.geometry("620x700")
        self.items = items
        self.thumbnail = thumbnail
        self.label = label
        self._thumb_cache: dict[int, ctk.CTkImage] = {}

        ctk.CTkLabel(self, text="Organize a ordem e exporte", font=ctk.CTkFont(size=16, weight="bold")).pack(pady=(16, 4))
        self.scroll = ctk.CTkScrollableFrame(self)
        self.scroll.pack(fill="both", expand=True, padx=16, pady=8)

        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.pack(fill="x", padx=16, pady=(4, 16))
        for text, cb in actions:
            ctk.CTkButton(buttons, text=text, height=38, command=lambda cb=cb: cb(list(self.items), self)).pack(
                side="left", expand=True, fill="x", padx=4)

        self.render()
        self.after(100, self.grab_set)  # modal; atrasado para a janela já estar mapeada

    def _thumb(self, item) -> ctk.CTkImage:
        key = id(item)
        if key not in self._thumb_cache:
            img = self.thumbnail(item).copy()
            img.thumbnail(THUMB)
            self._thumb_cache[key] = ctk.CTkImage(light_image=img, dark_image=img, size=img.size)
        return self._thumb_cache[key]

    def render(self):
        for w in self.scroll.winfo_children():
            w.destroy()
        for i, item in enumerate(self.items):
            row = ctk.CTkFrame(self.scroll)
            row.pack(fill="x", pady=4)
            ctk.CTkLabel(row, text=f"{i + 1}", width=28).pack(side="left", padx=(8, 0))
            ctk.CTkLabel(row, image=self._thumb(item), text="").pack(side="left", padx=8, pady=6)
            ctk.CTkLabel(row, text=self.label(item), anchor="w").pack(side="left", fill="x", expand=True)
            ctk.CTkButton(row, text="✕", width=32, fg_color="#c0392b", hover_color="#962d22",
                          command=lambda i=i: self.remove(i)).pack(side="right", padx=(2, 8))
            ctk.CTkButton(row, text="↓", width=32, command=lambda i=i: self.move(i, 1)).pack(side="right", padx=2)
            ctk.CTkButton(row, text="↑", width=32, command=lambda i=i: self.move(i, -1)).pack(side="right", padx=2)

    def move(self, i, delta):
        j = i + delta
        if 0 <= j < len(self.items):
            self.items[i], self.items[j] = self.items[j], self.items[i]
            self.render()

    def remove(self, i):
        self.items.pop(i)
        if not self.items:
            self.destroy()
        else:
            self.render()
