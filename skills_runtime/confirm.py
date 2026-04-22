"""
Confirmacao sincrona do chamador (GUI) a partir de um thread worker.

Uso:
    confirm = ConfirmGate(app)         # app = ctk.CTk raiz
    ok = confirm.pergunta("Fazer login agora?")
    if not ok:
        return
"""
from __future__ import annotations
from threading import Event
from typing import Any, Callable, Optional


class ConfirmGate:
    """Encapsula tkinter.messagebox.askyesno com chamada segura entre threads."""

    def __init__(self, app: Any, log_fn: Optional[Callable[[str, str], None]] = None):
        """
        app : instancia da janela raiz (ctk.CTk ou tk.Tk) com .after()
        log_fn : opcional, (role, texto) -> None, para ecoar a pergunta no chat
        """
        self.app = app
        self.log_fn = log_fn

    def pergunta(self, titulo: str, prompt: str, detalhe: str = "") -> bool:
        """Bloqueia ate o usuario responder yes/no. Seguro entre threads."""
        ev = Event()
        result: dict[str, bool] = {"ok": False}

        # ecoa no chat, se tiver callback
        if self.log_fn:
            try:
                self.log_fn("sistema", f"[Skill aguardando confirmacao] {prompt}"
                                       + (f"\n     {detalhe}" if detalhe else ""))
            except Exception:
                pass

        def _ask_in_main():
            try:
                from tkinter import messagebox
                msg = prompt + (f"\n\n{detalhe}" if detalhe else "")
                result["ok"] = bool(
                    messagebox.askyesno(titulo, msg, icon="warning")
                )
            except Exception:
                result["ok"] = False
            finally:
                ev.set()

        self.app.after(0, _ask_in_main)
        ev.wait()
        return result["ok"]
