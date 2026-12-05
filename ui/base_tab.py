"""Base comum a todas as abas: cabeçalho, drag & drop, diálogos de arquivo e acesso ao JobRunner."""
from __future__ import annotations

import os
from dataclasses import dataclass
from tkinter import filedialog

import customtkinter as ctk
from tkinterdnd2 import DND_FILES

from config_manager import ConfigManager
from ui import dialogs
from ui.job_runner import JobRunner

VIDEO_TYPES = [("Vídeos", "*.mp4 *.mkv *.mov *.avi *.webm *.m4v *.gif"), ("Todos os arquivos", "*.*")]


@dataclass
class AppContext:
    config: ConfigManager
    runner: JobRunner


class BaseTab(ctk.CTkFrame):
    #: Rótulo exibido na barra lateral. Também é a chave em config["default_folders"]
    #: — não renomeie sem migrar a configuração dos usuários.
    TAB_NAME = ""
    ICON = ""
    SUBTITLE = ""

    def __init__(self, master, ctx: AppContext):
        super().__init__(master, fg_color="transparent")
        self.ctx = ctx
        self.config_manager = ctx.config
        self.runner = ctx.runner
        self.last_dir = ""

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=24, pady=(20, 4))
        ctk.CTkLabel(header, text=f"{self.ICON}  {self.TAB_NAME}",
                     font=ctk.CTkFont(size=22, weight="bold"), anchor="w").pack(fill="x")
        if self.SUBTITLE:
            ctk.CTkLabel(header, text=self.SUBTITLE, text_color=("gray40", "gray60"),
                         anchor="w", justify="left").pack(fill="x")

        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=24, pady=(8, 16))

        self.drop_target_register(DND_FILES)
        self.dnd_bind("<<Drop>>", self._handle_drop)

    # ---- Drag & drop ------------------------------------------------------ #
    def _handle_drop(self, event):
        paths = [p for p in self.tk.splitlist(event.data) if p]
        if paths:
            self.last_dir = os.path.dirname(paths[0])
            self.on_files_dropped(paths)
        return event.action

    def on_files_dropped(self, paths: list[str]) -> None:
        """Sobrescreva. Por padrão carrega o primeiro arquivo como em `load_file`."""
        self.load_file(paths[0])

    def load_file(self, path: str) -> None:
        """Sobrescreva para reagir a um arquivo escolhido (diálogo ou arrastado)."""

    # ---- Diálogos --------------------------------------------------------- #
    def initial_dir(self) -> str:
        return self.last_dir or self.config_manager.get_default_folder(self.TAB_NAME)

    def browse(self, filetypes=VIDEO_TYPES) -> None:
        path = filedialog.askopenfilename(initialdir=self.config_manager.get_default_folder(self.TAB_NAME)
                                          or self.last_dir, filetypes=filetypes)
        if path:
            self.last_dir = os.path.dirname(path)
            self.load_file(path)

    def ask_open_files(self, filetypes=VIDEO_TYPES) -> list[str]:
        paths = list(filedialog.askopenfilenames(initialdir=self.initial_dir(), filetypes=filetypes))
        if paths:
            self.last_dir = os.path.dirname(paths[0])
        return paths

    def ask_save_file(self, ext: str, filetypes, source: str | None = None, suffix: str = "") -> str | None:
        """Pede o arquivo de saída sugerindo `<nome-da-entrada><suffix><ext>`.

        O diálogo nativo do Tk já confirma sobrescrita. Recusa salvar por cima da entrada.
        """
        initialfile = ""
        if source:
            initialfile = os.path.splitext(os.path.basename(source))[0] + suffix + ext
        path = filedialog.asksaveasfilename(initialdir=self.initial_dir(), initialfile=initialfile,
                                            defaultextension=ext, filetypes=filetypes)
        if not path:
            return None
        if source and os.path.exists(path) and os.path.samefile(path, source):
            dialogs.error("Erro", "O arquivo de saída não pode ser o mesmo arquivo de entrada.")
            return None
        return path


class FileField(ctk.CTkFrame):
    """Linha com o caminho do arquivo e um botão para escolher."""

    def __init__(self, master, variable: ctk.StringVar, command, button_text="Escolher arquivo…"):
        super().__init__(master, fg_color="transparent")
        self.grid_columnconfigure(0, weight=1)
        ctk.CTkEntry(self, textvariable=variable, state="readonly").grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ctk.CTkButton(self, text=button_text, width=140, command=command).grid(row=0, column=1)


def primary_button(master, text, command, **kw) -> ctk.CTkButton:
    return ctk.CTkButton(master, text=text, command=command, height=40,
                         font=ctk.CTkFont(size=14, weight="bold"), **kw)


def section(master, title: str) -> ctk.CTkFrame:
    """Cartão com título, usado para agrupar opções."""
    card = ctk.CTkFrame(master)
    card.pack(fill="x", pady=8)
    ctk.CTkLabel(card, text=title, font=ctk.CTkFont(size=13, weight="bold"),
                 anchor="w").pack(fill="x", padx=14, pady=(10, 4))
    return card
