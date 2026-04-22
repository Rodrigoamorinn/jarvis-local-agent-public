#!/usr/bin/env python3
"""
===========================================================
  XTTS v2 LOCAL TTS SERVER (pra Jarvis)

  Mantem o modelo XTTS v2 carregado em memoria e expoe HTTP
  em 127.0.0.1:11435. Sem isso, cada fala recarregaria 2GB
  de modelo (inviavel).

  Endpoints:
    GET  /health                 -> status do servidor
    POST /speak                  -> gera WAV
        body JSON: {"text": "...", "language": "pt" ou "en"}
        retorno: bytes audio/wav

    POST /speak_to_file          -> gera WAV e salva
        body JSON: {"text": "...", "language": "pt",
                    "output_path": "/tmp/x.wav"}
        retorno: {"path": "...", "duration_s": 2.3}

  Uso:
    ~/Jarvis/venv/bin/python ~/Jarvis/tts_xtts/server.py

  Auto-start (LaunchAgent):
    launchctl load ~/Library/LaunchAgents/com.jarvis.local.tts.plist

  O modelo demora 30-60s pra carregar na 1a vez. Depois cada
  fala leva 2-5s no Mac mini M4 (MPS accelerated).
===========================================================
"""
from __future__ import annotations

import io
import json
import os
import sys
import time
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOST = "127.0.0.1"
PORT = 11435

# Speaker built-in do XTTS v2. Define a IDENTIDADE VOCAL que vai falar
# tanto PT quanto EN. Opcoes populares no modelo:
#   - "Claribel Dervla"   (feminina, clara, bom pra PT e EN)
#   - "Daisy Studious"    (feminina, didatica)
#   - "Gracie Wise"       (feminina, calma)
#   - "Tammie Ema"        (feminina, expressiva)
#   - "Viktor Eka"        (masculina, grave)
#   - "Aaron Dreschner"   (masculina, narrativa)
#
# Pra voz personalizada (cloning), use XTTS_SPEAKER_WAV (arquivo WAV de 6-10s):
#   export XTTS_SPEAKER_WAV=~/Jarvis/tts_xtts/minha_voz.wav
DEFAULT_SPEAKER = os.environ.get("XTTS_SPEAKER", "Claribel Dervla")
SPEAKER_WAV     = os.environ.get("XTTS_SPEAKER_WAV", "").strip()
MODEL_NAME      = "tts_models/multilingual/multi-dataset/xtts_v2"

# --- carregamento do modelo (singleton, com lock pra thread-safety) ---
_model_lock = threading.Lock()
_tts = None
_device = None
_load_error = None
# Cache dos latents do speaker: extraidos 1 vez no load e reusados em toda
# sintese. E a otimizacao mais importante: get_conditioning_latents() leva
# ~0.5-1.5s e era chamado a CADA sintese. Reusar corta 30-50% do tempo.
_cached_gpt_latent = None
_cached_speaker_embed = None
# Params de inference calibrados pra velocidade no M4. Default do coqui-tts
# usa temperature=0.75 + top_k=50 + top_p=0.85 que sao bons mas lentos no MPS.
# 0.65/50/0.80 mantem qualidade e reduz ~10-15% no tempo de sampling.
_INFER_KW = dict(
    temperature=0.65,
    length_penalty=1.0,
    repetition_penalty=2.0,
    top_k=50,
    top_p=0.80,
    enable_text_splitting=False,   # ja chunkamos no cliente (200-400 chars)
)


def _escolher_device():
    """MPS no M4 > CPU. Algumas ops caem pra CPU mesmo com MPS."""
    try:
        import torch
        if torch.backends.mps.is_available():
            return "mps"
    except Exception:
        pass
    return "cpu"


def _preparar_latents(tts):
    """Extrai gpt_cond_latent + speaker_embedding UMA vez no startup.
    Usa speaker_wav se configurado (voice cloning) OU o built-in pre-computado.
    Economia: elimina ~1s de overhead por sintese.
    """
    global _cached_gpt_latent, _cached_speaker_embed
    t0 = time.time()
    try:
        model = tts.synthesizer.tts_model
        if SPEAKER_WAV and Path(SPEAKER_WAV).expanduser().exists():
            # Voice cloning: computa latents do WAV
            print(f"[xtts] extraindo latents do speaker_wav "
                  f"({Path(SPEAKER_WAV).name})...", flush=True)
            gpt, spk = model.get_conditioning_latents(
                audio_path=[str(Path(SPEAKER_WAV).expanduser())]
            )
        else:
            # Speaker built-in: latents ja vem pre-computados no modelo
            print(f"[xtts] carregando latents built-in de '{DEFAULT_SPEAKER}'...",
                  flush=True)
            spk_manager = model.speaker_manager
            # No coqui-tts 0.24.x o dict e indexado por nome do speaker
            sdata = spk_manager.speakers.get(DEFAULT_SPEAKER)
            if sdata is None:
                # fallback: computa do WAV de referencia do modelo
                raise RuntimeError(
                    f"Speaker '{DEFAULT_SPEAKER}' nao encontrado. "
                    f"Disponiveis: {list(spk_manager.speakers.keys())[:5]}..."
                )
            gpt = sdata["gpt_cond_latent"]
            spk = sdata["speaker_embedding"]
            # Ajusta device e dim
            import torch
            gpt = gpt.to(_device)
            spk = spk.to(_device)
            if gpt.dim() == 2:
                gpt = gpt.unsqueeze(0)
            if spk.dim() == 1:
                spk = spk.unsqueeze(0)
            if spk.dim() == 2:
                spk = spk.unsqueeze(-1)   # shape esperado: (1, 512, 1)

        _cached_gpt_latent = gpt
        _cached_speaker_embed = spk
        print(f"[xtts] latents OK em {time.time()-t0:.2f}s "
              f"(gpt={tuple(gpt.shape)}, spk={tuple(spk.shape)})", flush=True)
    except Exception as e:
        print(f"[xtts] AVISO: cache de latents falhou ({e}). "
              f"Vai cair no caminho lento (tts_to_file).", flush=True)
        _cached_gpt_latent = None
        _cached_speaker_embed = None


def _prewarm(tts):
    """Primeira sintese sempre demora (compila kernels MPS, aloca buffers).
    Roda uma dummy agora pra que a PRIMEIRA fala real do usuario ja seja rapida.
    """
    try:
        t0 = time.time()
        print("[xtts] pre-warm (sintetizando dummy)...", flush=True)
        tmp = Path(tempfile.gettempdir()) / "xtts_prewarm.wav"
        sintetizar("ok", "pt", str(tmp))
        try:
            tmp.unlink()
        except Exception:
            pass
        print(f"[xtts] pre-warm OK em {time.time()-t0:.2f}s "
              f"- proxima sintese sera ~2-3x mais rapida", flush=True)
    except Exception as e:
        print(f"[xtts] pre-warm falhou (nao fatal): {e}", flush=True)


def carregar_modelo():
    """Carrega XTTS v2 (uma vez). Pode demorar 30-60s na 1a vez."""
    global _tts, _device, _load_error
    with _model_lock:
        if _tts is not None:
            return _tts
        try:
            print("[xtts] Carregando XTTS v2... (1a vez leva 30-60s)", flush=True)
            t0 = time.time()
            # aceita licensa automaticamente (CPML non-commercial - uso pessoal)
            os.environ.setdefault("COQUI_TOS_AGREED", "1")
            from TTS.api import TTS  # pip install coqui-tts
            _device = _escolher_device()
            print(f"[xtts] device={_device}", flush=True)
            _tts = TTS(model_name=MODEL_NAME).to(_device)
            # Cache de latents (otimizacao principal)
            _preparar_latents(_tts)
            print(f"[xtts] modelo pronto em {time.time()-t0:.1f}s "
                  f"(speaker default='{DEFAULT_SPEAKER}')", flush=True)
            return _tts
        except Exception as e:
            _load_error = str(e)
            print(f"[xtts] ERRO ao carregar: {e}", flush=True)
            raise


def _sintetizar_fast(model, texto: str, idioma: str, output_path: str) -> float:
    """Caminho RAPIDO: usa inference() direto com latents cacheados.
    Bypass total do tts_to_file() -> economiza ~1s por chunk + overhead do
    wrapper Python. Cai pro caminho lento se algo der errado.
    """
    import soundfile as sf
    import numpy as np
    t0 = time.time()
    out = model.inference(
        text=texto,
        language=idioma,
        gpt_cond_latent=_cached_gpt_latent,
        speaker_embedding=_cached_speaker_embed,
        **_INFER_KW,
    )
    # out['wav'] pode ser tensor ou numpy dependendo da versao
    wav = out["wav"]
    try:
        wav = wav.cpu().numpy()
    except Exception:
        pass
    # XTTS v2 usa 24kHz sample rate
    sf.write(output_path, np.asarray(wav, dtype="float32"), 24000)
    return time.time() - t0


def sintetizar(texto: str, idioma: str, output_path: str) -> float:
    """Gera WAV e salva em output_path. Retorna duracao estimada em segundos.
    Tenta o caminho rapido (inference + latents cached) primeiro; se falhar,
    cai pro caminho classico tts_to_file() pra preservar funcionamento.
    """
    if idioma not in ("pt", "en"):
        idioma = "pt"
    tts = carregar_modelo()

    # Caminho rapido se temos latents cacheados
    if _cached_gpt_latent is not None and _cached_speaker_embed is not None:
        try:
            model = tts.synthesizer.tts_model
            return _sintetizar_fast(model, texto, idioma, output_path)
        except Exception as e:
            print(f"[xtts] fast-path falhou ({e}), usando tts_to_file", flush=True)
            # cai pro caminho abaixo

    # Caminho classico (fallback)
    t0 = time.time()
    kwargs = {
        "text": texto,
        "language": idioma,
        "file_path": output_path,
    }
    if SPEAKER_WAV and Path(SPEAKER_WAV).expanduser().exists():
        kwargs["speaker_wav"] = str(Path(SPEAKER_WAV).expanduser())
    else:
        kwargs["speaker"] = DEFAULT_SPEAKER

    tts.tts_to_file(**kwargs)
    return time.time() - t0


# ================= HTTP =================

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # silencioso (vai pro log do LaunchAgent quando rodar como daemon)
        return

    def _json(self, code, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            status = "ready" if _tts is not None else (
                "error" if _load_error else "loading"
            )
            self._json(200, {
                "status": status,
                "device": _device,
                "speaker": DEFAULT_SPEAKER,
                "speaker_wav": SPEAKER_WAV or None,
                "error": _load_error,
            })
            return
        self._json(404, {"error": "rota nao existe"})

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(n) if n else b""
            data = json.loads(raw.decode("utf-8") or "{}")
        except Exception as e:
            self._json(400, {"error": f"body invalido: {e}"})
            return

        texto = (data.get("text") or "").strip()
        idioma = (data.get("language") or "pt").lower()
        if not texto:
            self._json(400, {"error": "text vazio"})
            return

        if self.path == "/speak":
            # retorna WAV bytes direto
            try:
                with tempfile.NamedTemporaryFile(
                        suffix=".wav", delete=False) as tmp:
                    path = tmp.name
                dur = sintetizar(texto, idioma, path)
                audio = Path(path).read_bytes()
                try:
                    Path(path).unlink()
                except Exception:
                    pass
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(audio)))
                self.send_header("X-Synthesis-Seconds", f"{dur:.2f}")
                self.end_headers()
                self.wfile.write(audio)
            except Exception as e:
                self._json(500, {"error": str(e)})
            return

        if self.path == "/speak_to_file":
            out = data.get("output_path") or "/tmp/jarvis_xtts.wav"
            try:
                dur = sintetizar(texto, idioma, str(Path(out).expanduser()))
                self._json(200, {"path": out, "duration_s": round(dur, 2)})
            except Exception as e:
                self._json(500, {"error": str(e)})
            return

        self._json(404, {"error": "rota nao existe"})


def main():
    # pre-carrega modelo antes de abrir porta (cliente evita calls durante load)
    try:
        carregar_modelo()
        # Pre-warm: 1a sintese real sempre demora (compila kernels MPS). Roda
        # uma dummy aqui pra que a primeira fala do usuario ja seja rapida.
        if _tts is not None:
            _prewarm(_tts)
    except Exception as e:
        print(f"[xtts] FATAL: modelo nao carregou, mas servidor vai subir "
              f"pra /health reportar erro. {e}", flush=True)

    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"[xtts] ouvindo em http://{HOST}:{PORT}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("[xtts] shutdown", flush=True)


if __name__ == "__main__":
    main()
