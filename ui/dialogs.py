"""Diálogos com o visual do CustomTkinter (via CTkMessagebox), no lugar do tkinter.messagebox."""
from CTkMessagebox import CTkMessagebox


def info(title: str, message: str) -> None:
    CTkMessagebox(title=title, message=message, icon="check", option_1="OK", wraplength=360).get()


def warning(title: str, message: str) -> None:
    CTkMessagebox(title=title, message=message, icon="warning", option_1="OK", wraplength=360).get()


def error(title: str, message: str) -> None:
    CTkMessagebox(title=title, message=message, icon="cancel", option_1="OK", wraplength=360).get()


def ask_yes_no(title: str, message: str) -> bool:
    box = CTkMessagebox(title=title, message=message, icon="question",
                        option_1="Não", option_2="Sim", wraplength=360)
    return box.get() == "Sim"
