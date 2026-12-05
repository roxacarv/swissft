"""Seletor de arquivos nativo do sistema.

Ordem de tentativa:
1. xdg-desktop-portal (D-Bus, via `jeepney`): o mesmo seletor que os outros apps usam
   (GTK no GNOME/Cinnamon, KDE no Plasma, também no Wayland).
2. `zenity` (seletor GTK), se o portal não existir.
3. `tkinter.filedialog`, como último recurso.

O diálogo nativo roda numa thread; enquanto isso a thread da interface fica em
`wait_variable`, que continua processando eventos (a janela não "congela").

`filetypes` usa o formato do Tk: [("Vídeos", "*.mp4 *.mkv"), ("Todos os arquivos", "*.*")].
"""
from __future__ import annotations

import os
import secrets
import shutil
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog
from urllib.parse import unquote, urlparse

FileTypes = list[tuple[str, str]]

_backend_failed: set[str] = set()  # backends que falharam nesta sessão não são tentados de novo


# --------------------------------------------------------------------------- #
# API pública
# --------------------------------------------------------------------------- #
def open_file(parent, title="Abrir arquivo", initialdir="", filetypes: FileTypes | None = None) -> str | None:
    paths = _pick(parent, "open", title, initialdir, "", filetypes, multiple=False)
    return paths[0] if paths else None


def open_files(parent, title="Abrir arquivos", initialdir="", filetypes: FileTypes | None = None) -> list[str]:
    return _pick(parent, "open", title, initialdir, "", filetypes, multiple=True) or []


def save_file(parent, title="Salvar como", initialdir="", initialfile="", filetypes: FileTypes | None = None,
              defaultextension="") -> str | None:
    paths = _pick(parent, "save", title, initialdir, initialfile, filetypes, multiple=False)
    if not paths:
        return None
    path = paths[0]
    if defaultextension and not os.path.splitext(path)[1]:
        path += defaultextension  # os seletores nativos não acrescentam a extensão sozinhos
        # O seletor só confirmou a sobrescrita do nome sem extensão.
        if os.path.exists(path):
            from ui import dialogs
            if not dialogs.ask_yes_no("Arquivo existe", f"{os.path.basename(path)} já existe. Substituir?"):
                return None
    return path


def choose_folder(parent, title="Escolher pasta", initialdir="") -> str | None:
    paths = _pick(parent, "folder", title, initialdir, "", None, multiple=False)
    return paths[0] if paths else None


# --------------------------------------------------------------------------- #
# Despacho
# --------------------------------------------------------------------------- #
class _Unavailable(Exception):
    """O backend não existe neste sistema; tente o próximo."""


def _pick(parent, kind, title, initialdir, initialfile, filetypes, multiple):
    initialdir = initialdir if initialdir and os.path.isdir(initialdir) else os.path.expanduser("~")
    root = parent.winfo_toplevel() if parent is not None else tk._default_root
    for name, backend in (("portal", _portal), ("zenity", _zenity)):
        if name in _backend_failed:
            continue
        try:
            return _run_in_thread(root, backend, root, kind, title, initialdir, initialfile, filetypes, multiple)
        except Exception:  # noqa: BLE001 — indisponível ou quebrado: cai para o próximo
            _backend_failed.add(name)
    return _tk(root, kind, title, initialdir, initialfile, filetypes, multiple)


def _run_in_thread(root, fn, *args):
    done = tk.BooleanVar(master=root, value=False)
    box: dict = {}

    def target():
        try:
            box["result"] = fn(*args)
        except BaseException as exc:  # noqa: BLE001 — repassado à thread principal
            box["error"] = exc
        finally:
            root.after(0, done.set, True)

    threading.Thread(target=target, daemon=True).start()
    root.wait_variable(done)
    if "error" in box:
        raise box["error"]
    return box["result"]


def _patterns(spec: str) -> list[str]:
    """'*.mp4 *.mkv' -> ['*.mp4', '*.MP4', '*.mkv', '*.MKV'] (os globs do portal diferenciam maiúsculas)."""
    out = []
    for p in spec.split():
        out.append(p)
        if p.upper() != p:
            out.append(p.upper())
    return out


def _parent_xid(root) -> str:
    if os.environ.get("XDG_SESSION_TYPE") == "wayland" or not os.environ.get("DISPLAY"):
        return ""
    try:
        return f"x11:{int(root.wm_frame(), 16):x}"
    except (tk.TclError, ValueError):
        return ""


# --------------------------------------------------------------------------- #
# 1. xdg-desktop-portal
# --------------------------------------------------------------------------- #
def _portal(root, kind, title, initialdir, initialfile, filetypes, multiple):
    try:
        from jeepney import DBusAddress, MatchRule, message_bus, new_method_call
        from jeepney.io.blocking import Proxy, open_dbus_connection
    except ImportError as exc:
        raise _Unavailable() from exc

    try:
        conn = open_dbus_connection(bus="SESSION")
    except Exception as exc:  # noqa: BLE001
        raise _Unavailable() from exc

    with conn:
        token = "swissft_" + secrets.token_hex(8)
        sender = conn.unique_name.lstrip(":").replace(".", "_")
        request_path = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"
        rule = MatchRule(type="signal", interface="org.freedesktop.portal.Request",
                         member="Response", path=request_path)
        # Assina a resposta ANTES de chamar, para não perder o sinal.
        Proxy(message_bus, conn).AddMatch(rule)

        options = {"handle_token": ("s", token), "modal": ("b", True)}
        if filetypes:
            filters = [(label, [(0, p) for p in _patterns(spec)]) for label, spec in filetypes]
            options["filters"] = ("a(sa(us))", filters)
            options["current_filter"] = ("(sa(us))", filters[0])
        if kind == "save":
            options["current_folder"] = ("ay", initialdir.encode() + b"\0")
            if initialfile:
                options["current_name"] = ("s", initialfile)
            method = "SaveFile"
        else:
            options["current_folder"] = ("ay", initialdir.encode() + b"\0")
            options["multiple"] = ("b", bool(multiple))
            if kind == "folder":
                options["directory"] = ("b", True)
            method = "OpenFile"

        portal = DBusAddress("/org/freedesktop/portal/desktop", bus_name="org.freedesktop.portal.Desktop",
                             interface="org.freedesktop.portal.FileChooser")
        with conn.filter(rule) as queue:
            reply = conn.send_and_get_reply(
                new_method_call(portal, method, "ssa{sv}", (_parent_xid(root), title, options)))
            if reply.header.message_type.name == "error":
                raise _Unavailable(reply.body)
            signal = conn.recv_until_filtered(queue)

    response, results = signal.body
    if response != 0:  # 1 = cancelado, 2 = outro motivo
        return None
    uris = results.get("uris", ("as", []))[1]
    return [unquote(urlparse(u).path) for u in uris] or None


# --------------------------------------------------------------------------- #
# 2. zenity
# --------------------------------------------------------------------------- #
def _zenity(root, kind, title, initialdir, initialfile, filetypes, multiple):
    exe = shutil.which("zenity")
    if not exe:
        raise _Unavailable()
    cmd = [exe, "--file-selection", f"--title={title}"]
    start = os.path.join(initialdir, initialfile) if initialfile else initialdir.rstrip("/") + "/"
    cmd.append(f"--filename={start}")
    if kind == "save":
        cmd += ["--save", "--confirm-overwrite"]
    elif kind == "folder":
        cmd.append("--directory")
    if multiple:
        cmd += ["--multiple", "--separator=\n"]
    for label, spec in filetypes or []:
        cmd.append(f"--file-filter={label} | {' '.join(_patterns(spec))}")
    try:
        res = subprocess.run(cmd, capture_output=True, text=True)
    except OSError as exc:
        raise _Unavailable() from exc
    if res.returncode == 1:  # cancelado
        return None
    if res.returncode != 0:
        raise _Unavailable(res.stderr)
    paths = [p for p in res.stdout.splitlines() if p]
    return paths or None


# --------------------------------------------------------------------------- #
# 3. Tk (último recurso)
# --------------------------------------------------------------------------- #
def _tk(root, kind, title, initialdir, initialfile, filetypes, multiple):
    kw = dict(parent=root, title=title, initialdir=initialdir)
    if kind == "folder":
        path = filedialog.askdirectory(**kw)
        return [path] if path else None
    if filetypes:
        kw["filetypes"] = filetypes
    if kind == "save":
        path = filedialog.asksaveasfilename(initialfile=initialfile, **kw)
        return [path] if path else None
    if multiple:
        return list(filedialog.askopenfilenames(**kw)) or None
    path = filedialog.askopenfilename(**kw)
    return [path] if path else None
