from tkinter import filedialog

import customtkinter as ctk

from ui import dialogs
from ui.base_tab import BaseTab, section

THEMES = {"Sistema": "system", "Claro": "light", "Escuro": "dark"}


class ConfigTab(BaseTab):
    TAB_NAME = "Configurar"
    ICON = "⚙️"
    SUBTITLE = "Aparência e pastas iniciais de cada ferramenta."

    def __init__(self, master, ctx, tab_names: list[str]):
        super().__init__(master, ctx)

        card = section(self.body, "Tema")
        current = next((k for k, v in THEMES.items() if v == self.config_manager.get_theme()), "Escuro")
        self.theme_var = ctk.StringVar(value=current)
        ctk.CTkSegmentedButton(card, values=list(THEMES), variable=self.theme_var,
                               command=self.change_theme).pack(anchor="w", padx=14, pady=(0, 12))

        ctk.CTkLabel(self.body, text="Pasta inicial ao abrir arquivos", font=ctk.CTkFont(size=13, weight="bold"),
                     anchor="w").pack(fill="x", pady=(12, 0))
        folders = ctk.CTkScrollableFrame(self.body)
        folders.pack(fill="both", expand=True, pady=8)
        folders.grid_columnconfigure(1, weight=1)

        self.folder_vars: dict[str, ctk.StringVar] = {}
        for row, name in enumerate(tab_names):
            var = ctk.StringVar(value=self.config_manager.get_default_folder(name))
            self.folder_vars[name] = var
            ctk.CTkLabel(folders, text=name, anchor="w", width=160).grid(row=row, column=0, sticky="w", padx=8, pady=4)
            ctk.CTkEntry(folders, textvariable=var).grid(row=row, column=1, sticky="ew", padx=4)
            ctk.CTkButton(folders, text="…", width=36,
                          command=lambda v=var: self.pick_folder(v)).grid(row=row, column=2, padx=(4, 8))

        ctk.CTkButton(self.body, text="Salvar", height=38, command=self.save_all).pack(anchor="e", pady=(4, 0))

    def change_theme(self, label):
        theme = THEMES[label]
        self.config_manager.set_theme(theme)
        ctk.set_appearance_mode(theme)

    def pick_folder(self, var):
        folder = filedialog.askdirectory(initialdir=var.get() or None)
        if folder:
            var.set(folder)

    def save_all(self):
        for name, var in self.folder_vars.items():
            self.config_manager.set_default_folder(name, var.get().strip(), save=False)
        self.config_manager.save_config()
        dialogs.info("Configurações", "Configurações salvas!")
