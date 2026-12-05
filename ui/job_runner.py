"""Executa tarefas longas (ffmpeg) fora da thread da interface.

O Tkinter não é thread-safe: a thread de trabalho só escreve numa fila, e a
thread principal consome essa fila via `after()` para atualizar os widgets.
"""
from __future__ import annotations

import os
import queue
import threading
from typing import Any, Callable

import customtkinter as ctk

from core.ffmpeg import Cancelled, FFmpegProcess
from ui import dialogs


class Job:
    """Handle passado à função de trabalho para reportar progresso e rodar o ffmpeg."""

    def __init__(self, events: queue.Queue):
        self._events = events
        self._cancel_cb: Callable[[], None] | None = None
        self.cancelled = False

    def progress(self, fraction: float | None, text: str | None = None) -> None:
        self._events.put(("progress", fraction, text))

    def check_cancelled(self) -> None:
        if self.cancelled:
            raise Cancelled()

    def ffmpeg(self, args: list[str], duration: float | None = None, text: str | None = None) -> None:
        self.check_cancelled()
        proc = FFmpegProcess(args, duration)
        self._cancel_cb = proc.cancel
        try:
            proc.run(lambda f: self.progress(f, text))
        except Exception:
            # Não deixa arquivo de saída pela metade (a saída é sempre o último argumento).
            if os.path.isfile(args[-1]):
                try:
                    os.remove(args[-1])
                except OSError:
                    pass
            raise
        finally:
            self._cancel_cb = None

    def cancel(self) -> None:
        self.cancelled = True
        if self._cancel_cb:
            self._cancel_cb()


class JobRunner(ctk.CTkFrame):
    """Barra de status no rodapé: mensagem, barra de progresso e botão Cancelar."""

    POLL_MS = 80

    def __init__(self, master):
        super().__init__(master, corner_radius=0, height=44)
        self.grid_columnconfigure(1, weight=1)

        self.label = ctk.CTkLabel(self, text="Pronto", anchor="w", width=260)
        self.label.grid(row=0, column=0, padx=(16, 8), pady=8, sticky="w")

        self.bar = ctk.CTkProgressBar(self)
        self.bar.set(0)
        self.bar.grid(row=0, column=1, padx=8, sticky="ew")

        self.cancel_btn = ctk.CTkButton(self, text="Cancelar", width=90, state="disabled",
                                        fg_color="#c0392b", hover_color="#962d22", command=self._cancel)
        self.cancel_btn.grid(row=0, column=2, padx=(8, 16))

        self._job: Job | None = None
        self._events: queue.Queue = queue.Queue()
        self._indeterminate = False

    @property
    def busy(self) -> bool:
        return self._job is not None

    def run(self, title: str, work: Callable[[Job], Any],
            on_success: Callable[[Any], None] | None = None,
            on_error: Callable[[Exception], None] | None = None) -> bool:
        """Roda `work(job)` numa thread. Callbacks rodam na thread da interface."""
        if self.busy:
            dialogs.warning("Aguarde", "Já existe uma operação em andamento.")
            return False

        self._events = queue.Queue()
        self._job = Job(self._events)
        self._title = title
        self.label.configure(text=title)
        self.bar.set(0)
        self.cancel_btn.configure(state="normal")

        def target(job=self._job, events=self._events):
            try:
                events.put(("done", work(job)))
            except Exception as exc:  # noqa: BLE001 — repassado à interface
                events.put(("error", exc))

        threading.Thread(target=target, daemon=True).start()
        self.after(self.POLL_MS, self._poll, on_success, on_error)
        return True

    def _poll(self, on_success, on_error):
        try:
            while True:
                kind, *payload = self._events.get_nowait()
                if kind == "progress":
                    self._show_progress(*payload)
                else:
                    self._finish(kind, payload[0], on_success, on_error)
                    return
        except queue.Empty:
            pass
        self.after(self.POLL_MS, self._poll, on_success, on_error)

    def _show_progress(self, fraction, text):
        if fraction is None:
            if not self._indeterminate:
                self.bar.configure(mode="indeterminate")
                self.bar.start()
                self._indeterminate = True
        else:
            self._stop_indeterminate()
            self.bar.set(fraction)
        label = text or self._title
        self.label.configure(text=f"{label} — {fraction:.0%}" if fraction is not None else label)

    def _stop_indeterminate(self):
        if self._indeterminate:
            self.bar.stop()
            self.bar.configure(mode="determinate")
            self._indeterminate = False

    def _finish(self, kind, payload, on_success, on_error):
        self._stop_indeterminate()
        self._job = None
        self.cancel_btn.configure(state="disabled")
        if kind == "done":
            self.bar.set(1)
            self.label.configure(text="Concluído")
            if on_success:
                on_success(payload)
        elif isinstance(payload, Cancelled):
            self.bar.set(0)
            self.label.configure(text="Cancelado")
        else:
            self.bar.set(0)
            self.label.configure(text="Erro")
            if on_error:
                on_error(payload)
            else:
                dialogs.error("Erro", f"{self._title} falhou:\n\n{payload}")

    def _cancel(self):
        if self._job:
            self.label.configure(text="Cancelando…")
            self._job.cancel()
