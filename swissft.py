"""Swissft — canivete suíço de vídeo, imagem e PDF (interface para FFmpeg, Pillow e PyMuPDF).

Sem argumentos abre a interface; com argumentos roda a CLI (veja cli.py).
"""
import sys

import customtkinter as ctk
from tkinterdnd2 import TkinterDnD

from config_manager import ConfigManager
from core.ffmpeg import missing_binaries
from tabs.config_tab import ConfigTab
from tabs.image_split_tab import ImageSplitTab
from tabs.pdf_tab import PDFSplitTab
from tabs.video_overlay_tab import VideoOverlayTab
from tabs.video_resize_tab import VideoResizeTab
from tabs.video_rotate_tab import VideoRotateTab
from tabs.video_tabs import VideoConvertTab, VideoJoinTab, VideoSplitTab
from tabs.video_to_images_tab import VideoToImagesTab
from ui import dialogs
from ui.base_tab import AppContext
from ui.job_runner import JobRunner

TOOLS = [VideoConvertTab, VideoSplitTab, VideoJoinTab, VideoRotateTab,
         VideoResizeTab, VideoOverlayTab, VideoToImagesTab, ImageSplitTab, PDFSplitTab]


class SwissftApp(ctk.CTk, TkinterDnD.DnDWrapper):
    def __init__(self):
        super().__init__()
        self.TkdndVersion = TkinterDnD._require(self)
        self.title("Swissft — Vídeo, Imagem & PDF")
        self.geometry("1000x700")
        self.minsize(860, 600)

        self.config_manager = ConfigManager()
        ctk.set_appearance_mode(self.config_manager.get_theme())
        ctk.set_default_color_theme("blue")

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.runner = JobRunner(self)
        self.runner.grid(row=1, column=0, columnspan=2, sticky="ew")
        ctx = AppContext(config=self.config_manager, runner=self.runner)

        # Barra lateral
        sidebar = ctk.CTkFrame(self, width=210, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsw")
        sidebar.grid_rowconfigure(len(TOOLS) + 1, weight=1)
        ctk.CTkLabel(sidebar, text="Swissft", font=ctk.CTkFont(size=26, weight="bold")).grid(
            row=0, column=0, padx=20, pady=(22, 16), sticky="w")

        content = ctk.CTkFrame(self, fg_color="transparent", corner_radius=0)
        content.grid(row=0, column=1, sticky="nsew")
        content.grid_rowconfigure(0, weight=1)
        content.grid_columnconfigure(0, weight=1)

        # As páginas só são construídas na primeira vez que abrem: criar todos os widgets do
        # CustomTkinter na partida custava mais de 1 s. Nome, ícone e ordem vêm dos atributos de classe.
        self.content, self.ctx = content, ctx
        self.pages: dict[str, ctk.CTkFrame] = {}
        self.nav: dict[str, ctk.CTkButton] = {}
        names = [cls.TAB_NAME for cls in TOOLS]
        self.factories = {cls.TAB_NAME: (lambda c=cls: c(content, ctx)) for cls in TOOLS}
        self.factories[ConfigTab.TAB_NAME] = lambda: ConfigTab(content, ctx, names)

        entries = [(cls.TAB_NAME, cls.ICON, i + 1) for i, cls in enumerate(TOOLS)]
        entries.append((ConfigTab.TAB_NAME, ConfigTab.ICON, len(TOOLS) + 2))  # Configurar fica no rodapé
        for name, icon, row in entries:
            btn = ctk.CTkButton(
                sidebar, text=f"{icon}   {name}", anchor="w", height=38, corner_radius=8,
                fg_color="transparent", text_color=("gray10", "gray90"), hover_color=("gray75", "gray25"),
                command=lambda n=name: self.show(n))
            btn.grid(row=row, column=0, padx=10, pady=2, sticky="ew")
            self.nav[name] = btn
        ctk.CTkFrame(sidebar, height=12, fg_color="transparent").grid(row=len(TOOLS) + 3, column=0)

        self.show(TOOLS[0].TAB_NAME)
        self.after(300, self.check_dependencies)

    def show(self, name: str):
        if name not in self.pages:
            page = self.factories[name]()
            page.grid(row=0, column=0, sticky="nsew")
            self.pages[name] = page
        self.pages[name].tkraise()
        for n, btn in self.nav.items():
            btn.configure(fg_color=("gray75", "gray25") if n == name else "transparent")

    def check_dependencies(self):
        missing = missing_binaries()
        if missing:
            dialogs.warning("FFmpeg não encontrado",
                            f"Não encontrei {', '.join(missing)} no PATH. As ferramentas de vídeo não vão funcionar.\n\n"
                            "No Ubuntu/Debian: sudo apt install ffmpeg")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        from cli import main
        sys.exit(main(sys.argv[1:]))
    SwissftApp().mainloop()
