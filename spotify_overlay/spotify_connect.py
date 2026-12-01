"""Optional Spotify Connect sync: reads and sets Spotify's volume through the Web API.

Log in once with `python -m spotify_overlay.spotify_connect login <client_id>`.
The tokens are stored in %APPDATA%\\SpotifyOverlay\\spotify_tokens.json.
Without that file the overlay keeps using the local Windows volume mixer.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import logging
import queue
import secrets
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

from .config import config_dir
from .media import VolumeController

log = logging.getLogger(__name__)

REDIRECT_HOST = "127.0.0.1"
REDIRECT_PORT = 8888
REDIRECT_URI = f"http://{REDIRECT_HOST}:{REDIRECT_PORT}/callback"
SCOPES = "user-read-playback-state user-modify-playback-state"
AUTH_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
API_URL = "https://api.spotify.com/v1"


class SpotifyError(Exception):
    pass


def token_path():
    return config_dir() / "spotify_tokens.json"


def load_tokens() -> dict | None:
    try:
        return json.loads(token_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save_tokens(tokens: dict):
    token_path().write_text(json.dumps(tokens, indent=2), encoding="utf-8")


def _token_request(form: dict) -> dict:
    data = urllib.parse.urlencode(form).encode()
    req = urllib.request.Request(TOKEN_URL, data=data,
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as exc:
        raise SpotifyError(f"token request failed: HTTP {exc.code}") from exc


def login(client_id: str, timeout: float = 180.0):
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    state = secrets.token_urlsafe(16)
    result: dict = {}
    done = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            result.update({k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()})
            ok = "code" in result and result.get("state") == state
            text = ("Spotify Overlay is connected. You can close this tab." if ok
                    else "Login failed. Close this tab and try again.")
            body = f"<html><body><h3>{text}</h3></body></html>".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            done.set()

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer((REDIRECT_HOST, REDIRECT_PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        params = {
            "client_id": client_id, "response_type": "code", "redirect_uri": REDIRECT_URI,
            "scope": SCOPES, "state": state,
            "code_challenge_method": "S256", "code_challenge": challenge,
        }
        webbrowser.open(AUTH_URL + "?" + urllib.parse.urlencode(params))
        if not done.wait(timeout):
            raise SpotifyError("login timed out")
    finally:
        server.shutdown()
        server.server_close()
    if result.get("state") != state or "code" not in result:
        raise SpotifyError(result.get("error") or "login was not completed")

    tokens = _token_request({
        "grant_type": "authorization_code", "code": result["code"],
        "redirect_uri": REDIRECT_URI, "client_id": client_id, "code_verifier": verifier,
    })
    save_tokens({
        "client_id": client_id,
        "access_token": tokens["access_token"],
        "refresh_token": tokens["refresh_token"],
        "expires_at": time.time() + tokens.get("expires_in", 3600) - 60,
    })


def _access_token() -> str:
    tokens = load_tokens()
    if not tokens:
        raise SpotifyError("not logged in")
    if time.time() < tokens.get("expires_at", 0):
        return tokens["access_token"]
    refreshed = _token_request({
        "grant_type": "refresh_token", "refresh_token": tokens["refresh_token"],
        "client_id": tokens["client_id"],
    })
    tokens["access_token"] = refreshed["access_token"]
    tokens["expires_at"] = time.time() + refreshed.get("expires_in", 3600) - 60
    if "refresh_token" in refreshed:
        tokens["refresh_token"] = refreshed["refresh_token"]
    save_tokens(tokens)
    return tokens["access_token"]


def _api(method: str, path: str, query: dict | None = None):
    url = API_URL + path + ("?" + urllib.parse.urlencode(query) if query else "")
    req = urllib.request.Request(url, method=method,
                                 headers={"Authorization": "Bearer " + _access_token()})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            body = r.read()
            return json.loads(body) if body else None
    except urllib.error.HTTPError as exc:
        raise SpotifyError(f"{method} {path} failed: HTTP {exc.code}") from exc


def get_player() -> dict | None:
    return _api("GET", "/me/player")


def set_volume(percent: float):
    _api("PUT", "/me/player/volume", {"volume_percent": int(round(percent))})


class SpotifyConnectVolume(VolumeController):
    """Volume source backed by Spotify's active device instead of the Windows mixer."""

    def __init__(self, parent=None):
        super().__init__("spotify-connect", parent)

    def set_source(self, source_id: str):
        pass

    def _run(self):
        last_emit = None
        premute = None
        while not self._stop:
            cmd, arg = "poll", None
            try:
                cmd, arg, _ = self._q.get(timeout=1.5)
            except queue.Empty:
                pass
            try:
                if cmd == "set":
                    set_volume(arg * 100)
                elif cmd == "mute":
                    if arg:
                        premute = self.level if self.level >= 0 else 0.5
                        set_volume(0)
                    else:
                        set_volume((premute if premute is not None else 0.5) * 100)
                    self.muted = bool(arg)
                player = get_player()
            except (SpotifyError, OSError, ValueError) as exc:
                log.debug("spotify connect: %s", exc)
                level, muted = -1.0, False
            else:
                device = (player or {}).get("device") or {}
                volume = device.get("volume_percent")
                level = -1.0 if volume is None or not device.get("supports_volume", True) else volume / 100
                muted = self.muted
            self.level, self.muted = level, muted
            key = (round(level, 3), muted)
            if key != last_emit:
                last_emit = key
                self.volumeChanged.emit(level, muted)


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["login"] and len(args) == 2:
        login(args[1])
        print("Connected to Spotify. Start Spotify Overlay to use Spotify's volume.")
        return 0
    if args[:1] == ["logout"]:
        token_path().unlink(missing_ok=True)
        print("Removed the stored Spotify login.")
        return 0
    print("usage: python -m spotify_overlay.spotify_connect login <client_id> | logout")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
