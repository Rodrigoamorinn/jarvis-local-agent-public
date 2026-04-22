"""
process_supervisor.py — Supervisor de processos do Jarvis.

PROBLEMA QUE RESOLVE:
  Quando o usuario clica STOP, o Jarvis tem que parar TUDO:
    - Thread que esta streamando o LLM
    - subprocess rodando shell/Python
    - Fila de TTS falando
    - Whisper transcrevendo
    - Qualquer filho (psutil children recursive)

  Antes: o stop so setava um flag que era checado "quando desse". Subprocess
  longos ignoravam. Threads presas em urllib.request.urlopen ignoravam.
  O usuario tinha que matar no terminal (pkill).

  Agora: stop e nuclear. Cancel event + SIGTERM escalado pra SIGKILL + kill
  recursivo de filhos + drenagem da fila TTS + limpeza de estado.

USO NO GUI:

    from process_supervisor import Supervisor
    supervisor = Supervisor()

    # No handler do botao STOP:
    def on_stop_click():
        supervisor.stop_all()
        update_status('PARADO')

    # Antes de comecar nova tarefa:
    def on_send_click(text):
        supervisor.reset()
        threading.Thread(target=run_task, args=(text,), daemon=True).start()

    # Dentro de run_task:
    def run_task(text):
        for chunk in llm_stream(text):
            if supervisor.is_cancelled():
                return
            append_to_gui(chunk)

        if supervisor.is_cancelled():
            return

        proc = subprocess.Popen(cmd, stdout=PIPE, stderr=PIPE)
        supervisor.track_process(proc)
        while proc.poll() is None:
            if supervisor.is_cancelled():
                break  # supervisor ja mandou SIGTERM
            time.sleep(0.05)

REQUISITO: pip install psutil
"""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from typing import Optional

try:
    import psutil
    HAS_PSUTIL = True
except ImportError:
    HAS_PSUTIL = False


# Processos que nao devem ser mortos pelo stop (servicos persistentes)
PROTECTED_PROCESS_NAMES = {
    "ollama", "ollama serve",
    "nexus",
    "launchd",
    "Python",  # o proprio Jarvis
}


class Supervisor:
    """Supervisor central. Uma instancia por processo do Jarvis."""

    def __init__(self) -> None:
        self._cancel_event = threading.Event()
        self._processes: list[subprocess.Popen] = []
        self._threads: list[threading.Thread] = []
        self._lock = threading.Lock()
        self._tts_stop_url = "http://127.0.0.1:11435/stop"

    # ---------- API pra quem esta rodando tarefa ----------

    def is_cancelled(self) -> bool:
        """Checa se o STOP foi pedido. Chame frequentemente em loops."""
        return self._cancel_event.is_set()

    def track_process(self, proc: subprocess.Popen) -> None:
        """Registra um Popen pra que o stop possa mata-lo."""
        with self._lock:
            self._processes.append(proc)

    def track_thread(self, thread: threading.Thread) -> None:
        """Registra uma Thread (so pra referencia; Python nao mata thread forcado)."""
        with self._lock:
            self._threads.append(thread)

    def check_or_raise(self) -> None:
        """Levanta CancelledError se o stop foi pedido. Chame em pontos seguros."""
        if self._cancel_event.is_set():
            raise CancelledError("operacao cancelada pelo usuario")

    # ---------- API do botao STOP ----------

    def stop_all(self, *, grace_period: float = 1.5) -> dict:
        """
        STOP NUCLEAR. Chamado pelo botao STOP do GUI.

        Ordem:
          1. Seta cancel_event (todos os loops que checam param)
          2. SIGTERM nos Popen rastreados
          3. Espera grace_period segundos
          4. SIGKILL nos que sobraram
          5. psutil.children(recursive=True) -> kill em filhos nao-protegidos
          6. POST em http://127.0.0.1:11435/stop (drena fila TTS)
          7. Limpa estado interno

        Retorna dict com estatisticas.
        """
        stats = {
            "cancel_event_set": False,
            "procs_sigterm": 0,
            "procs_sigkill": 0,
            "children_killed": 0,
            "tts_stopped": False,
            "errors": [],
        }

        # 1. Seta evento
        self._cancel_event.set()
        stats["cancel_event_set"] = True

        # 2 + 3 + 4. SIGTERM -> espera -> SIGKILL
        with self._lock:
            procs = list(self._processes)

        for proc in procs:
            try:
                if proc.poll() is None:
                    proc.terminate()
                    stats["procs_sigterm"] += 1
            except Exception as e:
                stats["errors"].append(f"terminate: {e}")

        deadline = time.time() + grace_period
        for proc in procs:
            while time.time() < deadline and proc.poll() is None:
                time.sleep(0.05)
            if proc.poll() is None:
                try:
                    proc.kill()
                    stats["procs_sigkill"] += 1
                except Exception as e:
                    stats["errors"].append(f"kill: {e}")

        # 5. Mata filhos recursivos (psutil)
        if HAS_PSUTIL:
            try:
                parent = psutil.Process(os.getpid())
                children = parent.children(recursive=True)
                for child in children:
                    try:
                        name = child.name() or ""
                        # Preserva servicos
                        if any(p.lower() in name.lower() for p in PROTECTED_PROCESS_NAMES):
                            continue
                        # Preserva o proprio GUI (PID muito proximo)
                        if child.pid == os.getpid():
                            continue
                        child.terminate()
                        stats["children_killed"] += 1
                    except psutil.NoSuchProcess:
                        pass
                    except Exception as e:
                        stats["errors"].append(f"child terminate {child.pid}: {e}")

                # Espera e forca SIGKILL no que sobrou
                _, alive = psutil.wait_procs(children, timeout=grace_period)
                for child in alive:
                    try:
                        name = child.name() or ""
                        if any(p.lower() in name.lower() for p in PROTECTED_PROCESS_NAMES):
                            continue
                        child.kill()
                    except Exception as e:
                        stats["errors"].append(f"child kill {child.pid}: {e}")
            except Exception as e:
                stats["errors"].append(f"psutil: {e}")

        # 6. Drena TTS (se estiver falando, para)
        try:
            import urllib.request
            req = urllib.request.Request(self._tts_stop_url, method="POST")
            urllib.request.urlopen(req, timeout=1.0)
            stats["tts_stopped"] = True
        except Exception:
            # TTS pode nao ter endpoint /stop — tudo bem
            pass

        # 7. Limpa estado
        with self._lock:
            self._processes.clear()
            # Nao limpa threads — Python nao mata thread forcado mesmo

        return stats

    def reset(self) -> None:
        """Chame ANTES de comecar uma nova tarefa."""
        self._cancel_event.clear()
        with self._lock:
            # Remove processos que ja terminaram
            self._processes = [p for p in self._processes if p.poll() is None]
            self._threads = [t for t in self._threads if t.is_alive()]

    # ---------- Helpers de execucao ----------

    def run_subprocess(
        self,
        command: str,
        *,
        timeout: Optional[float] = None,
        check_cancel_interval: float = 0.05,
    ) -> subprocess.CompletedProcess:
        """
        Roda um comando shell rastreando pra stop_all().
        Interrompe limpo se o cancel_event disparar.
        """
        proc = subprocess.Popen(
            command, shell=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True,
        )
        self.track_process(proc)

        start = time.time()
        stdout_chunks: list[str] = []
        stderr_chunks: list[str] = []

        while proc.poll() is None:
            if self._cancel_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise CancelledError("comando cancelado")
            if timeout and (time.time() - start) > timeout:
                proc.terminate()
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise TimeoutError(f"timeout apos {timeout}s")
            time.sleep(check_cancel_interval)

        # Se o cancel foi pedido entre a checagem do loop e a saida do proc
        # (ex: stop_all() mandou SIGTERM e o proc terminou antes do proximo poll),
        # ainda precisamos honrar o cancelamento
        if self._cancel_event.is_set():
            try:
                proc.communicate(timeout=0.5)
            except Exception:
                pass
            raise CancelledError("comando cancelado durante execucao")

        out, err = proc.communicate()
        stdout_chunks.append(out or "")
        stderr_chunks.append(err or "")

        return subprocess.CompletedProcess(
            command, proc.returncode,
            "".join(stdout_chunks), "".join(stderr_chunks),
        )


class CancelledError(Exception):
    """Levantada quando uma operacao e cancelada pelo Supervisor."""
    pass


# ---------- Instancia global (opcional) ----------

GLOBAL = Supervisor()


# ---------- Teste manual ----------

if __name__ == "__main__":
    import sys

    print("Teste 1: roda 'sleep 10' e mata com stop_all apos 1s")
    sup = Supervisor()

    def delayed_stop():
        time.sleep(1)
        print("  -> mandando stop_all")
        stats = sup.stop_all()
        print(f"  -> stats: {stats}")

    t = threading.Thread(target=delayed_stop, daemon=True)
    t.start()

    try:
        sup.run_subprocess("sleep 10", timeout=15)
        print("  FAIL: deveria ter sido cancelado")
    except CancelledError:
        print("  OK: cancelado")

    print()
    print("Teste 2: reset e nova tarefa rapida")
    sup.reset()
    result = sup.run_subprocess("echo hello")
    print(f"  OK: exit={result.returncode}, stdout={result.stdout.strip()!r}")
