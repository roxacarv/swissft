"""Selecionar, reordenar e exportar páginas de um PDF (novo PDF ou PNGs em ZIP)."""
from __future__ import annotations

import os
import zipfile
from tkinter import filedialog

import customtkinter as ctk
import fitz  # PyMuPDF
from PIL import Image

from ui import dialogs
from ui.base_tab import BaseTab, FileField
from ui.reorder_window import ReorderWindow
from ui.thumb_grid import ThumbGrid

PDF_TYPES = [("Arquivos PDF", "*.pdf")]


def render_page(pdf_path: str, index: int, zoom: float) -> Image.Image:
    with fitz.open(pdf_path) as doc:
        pix = doc.load_page(index).get_pixmap(matrix=fitz.Matrix(zoom, zoom))
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


class ZoomWindow(ctk.CTkToplevel):
    def __init__(self, parent, pdf_path: str, index: int):
        super().__init__(parent)
        self.title(f"Página {index + 1}")
        self.geometry("820x920")
        try:
            img = render_page(pdf_path, index, 2.0)
        except Exception as exc:
            self.destroy()
            dialogs.error("Erro", f"Erro ao ampliar página:\n{exc}")
            return
        img.thumbnail((780, 4000))
        scroll = ctk.CTkScrollableFrame(self)
        scroll.pack(fill="both", expand=True, padx=10, pady=10)
        self._img = ctk.CTkImage(light_image=img, dark_image=img, size=img.size)
        ctk.CTkLabel(scroll, image=self._img, text="").pack(pady=10)
        ctk.CTkButton(self, text="Fechar", command=self.destroy).pack(pady=10)
        self.bind("<Escape>", lambda e: self.destroy())


class PDFSplitTab(BaseTab):
    TAB_NAME = "Dividir PDF"
    ICON = "📄"
    SUBTITLE = "Clique nas páginas para selecionar (duplo clique amplia), depois reordene e exporte."

    def __init__(self, master, ctx):
        super().__init__(master, ctx)
        self.file_var = ctk.StringVar()
        self.pdf_path: str | None = None

        FileField(self.body, self.file_var, lambda: self.browse(PDF_TYPES), button_text="Escolher PDF…").pack(fill="x")

        bar = ctk.CTkFrame(self.body, fg_color="transparent")
        bar.pack(fill="x", pady=(10, 0))
        self.status = ctk.CTkLabel(bar, text="", text_color=("gray40", "gray60"))
        self.status.pack(side="left")
        self.next_btn = ctk.CTkButton(bar, text="Próximo (organizar) →", state="disabled",
                                      fg_color="#e67e22", hover_color="#ca6b15", command=self.open_reorder)
        self.next_btn.pack(side="right")
        ctk.CTkButton(bar, text="Selecionar todas", width=130, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=lambda: self.thumbs.select_all()).pack(side="right", padx=8)

        self.thumbs = ThumbGrid(self.body, label_text="Páginas", on_change=self.on_selection,
                              on_open=lambda i: ZoomWindow(self, self.pdf_path, i))
        self.thumbs.pack(fill="both", expand=True, pady=12)

    def on_selection(self, selected):
        self.next_btn.configure(state="normal" if selected else "disabled")
        if self.pdf_path:
            self.status.configure(text=f"{len(selected)} página(s) selecionada(s)")

    def load_file(self, path):
        try:
            doc = fitz.open(path)
        except Exception as exc:
            dialogs.error("Erro", f"Erro ao abrir PDF:\n{exc}")
            return
        self.pdf_path = path
        self.file_var.set(path)
        self.thumbs.clear()
        with doc:
            for i, page in enumerate(doc):
                pix = page.get_pixmap(matrix=fitz.Matrix(0.25, 0.25))
                self.thumbs.add(Image.frombytes("RGB", (pix.width, pix.height), pix.samples), f"Pág. {i + 1}")

    def open_reorder(self):
        pdf = self.pdf_path
        ReorderWindow(self, "Reordenar páginas", list(self.thumbs.selected),
                      thumbnail=lambda i: render_page(pdf, i, 0.3),
                      label=lambda i: f"Página original {i + 1}",
                      actions=[("Gerar novo PDF", self.save_pdf), ("Exportar PNGs (ZIP)", self.save_zip)])

    def _ask_out(self, window, ext, filetypes, suffix):
        initialfile = os.path.splitext(os.path.basename(self.pdf_path))[0] + suffix + ext
        out = filedialog.asksaveasfilename(parent=window, initialdir=self.initial_dir(), initialfile=initialfile,
                                           defaultextension=ext, filetypes=filetypes)
        if out and os.path.exists(out) and os.path.samefile(out, self.pdf_path):
            dialogs.error("Erro", "O arquivo de saída não pode ser o PDF original.")
            return None
        return out or None

    def save_pdf(self, pages, window):
        out = self._ask_out(window, ".pdf", PDF_TYPES, "_paginas")
        if not out:
            return
        try:
            with fitz.open(self.pdf_path) as src, fitz.open() as dst:
                for i in pages:
                    dst.insert_pdf(src, from_page=i, to_page=i)
                dst.save(out, garbage=3, deflate=True)
        except Exception as exc:
            dialogs.error("Erro", f"Falha ao salvar PDF:\n{exc}")
            return
        window.destroy()
        dialogs.info("Pronto!", f"Novo PDF salvo em:\n{out}")

    def save_zip(self, pages, window):
        out = self._ask_out(window, ".zip", [("ZIP", "*.zip")], "_paginas")
        if not out:
            return
        try:
            with fitz.open(self.pdf_path) as doc, zipfile.ZipFile(out, "w") as zf:
                for n, i in enumerate(pages, 1):
                    png = doc.load_page(i).get_pixmap(matrix=fitz.Matrix(2, 2)).tobytes("png")
                    zf.writestr(f"pagina_{n:03d}_orig_{i + 1}.png", png)
        except Exception as exc:
            dialogs.error("Erro", f"Falha ao criar ZIP:\n{exc}")
            return
        window.destroy()
        dialogs.info("Pronto!", f"ZIP salvo em:\n{out}")
