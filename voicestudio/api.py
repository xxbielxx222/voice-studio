"""Webhook / API local: gera voz, lista vozes e transcreve por HTTP.

    GET  /ping                      estado do app (sem chave)
    GET  /voices                    vozes da biblioteca
    POST /tts         JSON          texto -> áudio (bytes) ou arquivo na pasta de saída
    POST /transcribe  JSON ou áudio áudio -> texto + trechos

Todas as rotas, menos /ping, exigem a chave no cabeçalho `X-API-Key` (ou `Authorization: Bearer`).
Por padrão escuta só em 127.0.0.1; o acesso pela rede é uma opção explícita.
"""
from __future__ import annotations

import hmac
import io
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np
import soundfile as sf
from PySide6.QtCore import QObject, Signal

from . import APP_NAME, OUTPUT_DIR, VERSION
from .audio import PRESETS, master, normalize, save_audio, silence
from .speak import prepare
from .text import split_text

MAX_BODY = 60 * 1024 * 1024
FORMATS = {"wav": "audio/wav", "mp3": "audio/mpeg", "flac": "audio/flac"}
DEFAULT_PORT = 8765


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def new_key() -> str:
    return secrets.token_urlsafe(24)


def _quiet(*_):
    pass


class ApiServer(QObject):
    log = Signal(str)       # uma linha por requisição, para a página do Webhook
    changed = Signal()      # ligou / desligou

    def __init__(self, engine, bank, config: dict, touch, parent=None):
        super().__init__(parent)
        self.engine, self.bank, self.config, self.touch = engine, bank, config, touch
        self.key = ""
        self.host, self.port = "127.0.0.1", DEFAULT_PORT
        self._server: ThreadingHTTPServer | None = None

    # ---------- ciclo de vida ----------
    @property
    def running(self) -> bool:
        return self._server is not None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self, port: int, key: str, lan: bool = False) -> None:
        self.stop()
        api = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_):  # silencia o log padrão no console
                pass

            def do_GET(self):
                api._handle(self, "GET")

            def do_POST(self):
                api._handle(self, "POST")

        self.key, self.port, self.host = key, port, ("0.0.0.0" if lan else "127.0.0.1")
        self._server = ThreadingHTTPServer((self.host, port), Handler)  # OSError se a porta estiver ocupada
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        self.changed.emit()

    def stop(self) -> None:
        if self._server is not None:
            server, self._server = self._server, None
            server.shutdown()
            server.server_close()
            self.changed.emit()

    # ---------- HTTP ----------
    def _handle(self, req: BaseHTTPRequestHandler, method: str) -> None:
        started = time.time()
        url = urlparse(req.path)
        route = url.path.rstrip("/") or "/"
        try:
            if route != "/ping" and not self._authorized(req):
                raise ApiError(401, "Chave de acesso ausente ou inválida (cabeçalho X-API-Key).")
            length = int(req.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                raise ApiError(413, "Corpo da requisição grande demais (máx. 60 MB).")
            body = req.rfile.read(length) if length else b""
            status, ctype, payload, headers = self._route(method, route, parse_qs(url.query), req, body)
        except ApiError as exc:
            status, ctype, payload, headers = exc.status, "application/json", {"error": str(exc)}, {}
        except Exception as exc:  # erro do modelo ou do arquivo: devolve a mensagem em vez de derrubar a conexão
            status, ctype, payload, headers = 500, "application/json", {"error": f"{type(exc).__name__}: {exc}"}, {}
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if isinstance(payload, (dict, list)) else payload
        try:
            req.send_response(status)
            req.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype == "application/json" else ""))
            req.send_header("Content-Length", str(len(data)))
            for name, value in headers.items():
                req.send_header(name, value)
            req.end_headers()
            req.wfile.write(data)
        except OSError:
            pass  # o cliente desistiu
        self.touch()
        self.log.emit(f"{method} {route} → {status}  ({time.time() - started:.1f}s, {req.client_address[0]})")

    def _authorized(self, req: BaseHTTPRequestHandler) -> bool:
        given = req.headers.get("X-API-Key") or ""
        auth = req.headers.get("Authorization") or ""
        if not given and auth.lower().startswith("bearer "):
            given = auth[7:].strip()
        return bool(self.key) and hmac.compare_digest(given.encode(), self.key.encode())

    def _route(self, method, route, query, req, body):
        if method == "GET" and route == "/ping":
            return 200, "application/json", {"ok": True, "app": APP_NAME, "version": VERSION,
                                             "model_loaded": self.engine.loaded}, {}
        if method == "GET" and route == "/voices":
            return 200, "application/json", {"voices": [
                {"id": v.id, "name": v.name, "kind": v.kind, "note": v.note} for v in self.bank.list()]}, {}
        if method == "POST" and route == "/tts":
            return self._tts(self._json(body))
        if method == "POST" and route == "/transcribe":
            return self._transcribe(req, body, query)
        raise ApiError(404, "Rota desconhecida. Disponíveis: GET /ping, GET /voices, POST /tts, POST /transcribe.")

    @staticmethod
    def _json(body: bytes) -> dict:
        try:
            data = json.loads(body.decode("utf-8") or "{}")
        except ValueError:
            raise ApiError(400, "O corpo precisa ser JSON válido.")
        if not isinstance(data, dict):
            raise ApiError(400, "O corpo precisa ser um objeto JSON.")
        return data

    # ---------- /tts ----------
    def _voice(self, body: dict):
        wanted = str(body.get("voice") or "").strip()
        if wanted:
            for v in self.bank.list():
                if wanted in (v.id, v.name) or wanted.lower() == v.name.lower():
                    return v
            raise ApiError(404, f"Voz “{wanted}” não encontrada na biblioteca. Consulte GET /voices.")
        ref = str(body.get("ref_audio") or "").strip()
        if ref:
            if not Path(ref).is_file():
                raise ApiError(400, f"Arquivo de amostra não encontrado: {ref}")
            return self.bank.session_clone(ref, str(body.get("ref_text") or ""))
        return self.bank.session_design(str(body.get("instruct") or ""), key="api")

    def _tts(self, body: dict):
        text = str(body.get("text") or "").strip()
        if not text:
            raise ApiError(400, "O campo “text” é obrigatório.")
        fmt = str(body.get("format") or "wav").lower()
        preset = str(body.get("preset") or "raw").lower()
        if fmt not in FORMATS:
            raise ApiError(400, f"Formato inválido. Use: {', '.join(FORMATS)}.")
        if preset not in {key for _, key, _ in PRESETS}:
            raise ApiError(400, f"Predefinição inválida. Use: {', '.join(key for _, key, _ in PRESETS)}.")
        try:
            opts = dict(speed=min(2.0, max(0.5, float(body.get("speed", 1.0)))),
                        steps=min(64, max(4, int(body.get("steps", 32)))),
                        guidance=min(6.0, max(0.0, float(body.get("guidance", 2.0)))))
            gap = min(3.0, max(0.0, float(body.get("gap_ms", 80)) / 1000))
        except (TypeError, ValueError):
            raise ApiError(400, "speed, steps, guidance e gap_ms precisam ser números.")
        lang = str(body.get("language") or "").strip() or None
        verify = bool(body.get("verify", True))
        voice = self._voice(body)
        sr = self.engine.sample_rate
        parts, scores = [], []
        for line in split_text(text, "auto") or [text]:
            if verify:
                audio, score, _ = self.engine.synth_checked(line, voice, language=lang, log=_quiet, **opts)
                scores.append(score)
            else:
                audio = self.engine.synth(prepare(line, lang), voice, language=lang, log=_quiet, **opts)
            parts += [normalize(audio), silence(gap, sr)]
        audio = master(np.concatenate(parts[:-1]), sr, preset)
        seconds = len(audio) / sr
        fidelity = round(min(scores), 3) if scores else None
        if str(body.get("output") or "audio").lower() == "file":
            folder = Path(self.config.get("out_dir") or OUTPUT_DIR)
            path = folder / f"api_{time.strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(2)}.{fmt}"
            save_audio(path, audio, sr)
            return 200, "application/json", {"file": str(path), "seconds": round(seconds, 2), "fidelity": fidelity}, {}
        buf = io.BytesIO()
        sf.write(buf, np.clip(audio, -1.0, 1.0), sr, format=fmt.upper())
        headers = {"X-Audio-Seconds": f"{seconds:.2f}"}
        if fidelity is not None:
            headers["X-Fidelity"] = str(fidelity)
        return 200, FORMATS[fmt], buf.getvalue(), headers

    # ---------- /transcribe ----------
    def _transcribe(self, req, body: bytes, query: dict):
        lang = (query.get("language") or [""])[0] or None
        if (req.headers.get("Content-Type") or "").startswith("application/json"):
            data = self._json(body)
            path = str(data.get("path") or "")
            lang = str(data.get("language") or "") or lang
            if not Path(path).is_file():
                raise ApiError(400, "Informe “path” com um arquivo de áudio ou vídeo existente neste computador.")
        else:
            if not body:
                raise ApiError(400, "Envie o áudio no corpo da requisição ou um JSON com “path”.")
            tmp = self.bank.session / "api"
            tmp.mkdir(parents=True, exist_ok=True)
            path = str(tmp / f"upload_{secrets.token_hex(4)}.audio")
            Path(path).write_bytes(body)
        text, segments = self.engine.transcribe(path, lang, log=_quiet)
        return 200, "application/json", {"text": text, "segments": [
            {"start": round(a, 2), "end": round(b, 2), "text": t} for a, b, t in segments]}, {}
