#!/usr/bin/env python3
"""Mint a short-lived GitHub App installation token for agent PRs (#30).

    export GH_TOKEN="$(python3 scripts/app_token.py)"

Uses only Python's standard library + `openssl` (no PyJWT/cryptography needed).
Reads `~/.config/exscriptor-agent/config.json` (or `--config` / `EXSCRIPTOR_APP_CONFIG`):

    {
      "app_id": "123456",
      "installation_id": "78901234",
      "private_key_path": "~/.config/exscriptor-agent/private-key.pem"
    }
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import ssl
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

DEFAULT_CONFIG = Path("~/.config/exscriptor-agent/config.json")


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def build_jwt(app_id: str, private_key_path: Path, *, now: int | None = None) -> str:
    """Build and RS256-sign a GitHub App JWT (valid 9 minutes) using `openssl`."""
    ts = int(time.time()) if now is None else int(now)
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64url(json.dumps({"iat": ts - 60, "exp": ts + 540, "iss": str(app_id)}, separators=(",", ":")).encode())
    signing_input = f"{header}.{payload}".encode("ascii")
    res = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", str(private_key_path)],
        input=signing_input,
        capture_output=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"openssl failed to sign JWT: {res.stderr.decode(errors='replace').strip()}")
    return f"{header}.{payload}.{_b64url(res.stdout)}"


def load_config(path: Path) -> tuple[str, str, Path]:
    cfg = json.loads(path.expanduser().read_text(encoding="utf-8"))
    app_id = str(cfg.get("app_id") or "").strip()
    inst_id = str(cfg.get("installation_id") or "").strip()
    key_raw = str(cfg.get("private_key_path") or "").strip()
    if not (app_id and inst_id and key_raw):
        raise ValueError(f"{path}: config must set app_id, installation_id, and private_key_path")
    key_path = Path(key_raw).expanduser()
    if not key_path.is_file():
        raise FileNotFoundError(f"private key not found: {key_path}")
    return app_id, inst_id, key_path


def ssl_context() -> ssl.SSLContext:
    """Return an SSLContext with a working CA bundle on macOS Python.org installs."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        pass
    for ca in ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt"):
        if Path(ca).is_file():
            return ssl.create_default_context(cafile=ca)
    return ssl.create_default_context()


def fetch_installation_token(app_id: str, installation_id: str, private_key_path: Path) -> str:
    token_jwt = build_jwt(app_id, private_key_path)
    req = urllib.request.Request(
        f"https://api.github.com/app/installations/{installation_id}/access_tokens",
        data=b"{}",
        method="POST",
        headers={
            "Authorization": f"Bearer {token_jwt}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "exscriptor-app-token",
        },
    )
    with urllib.request.urlopen(req, timeout=30, context=ssl_context()) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    tok = body.get("token")
    if not tok:
        raise RuntimeError("GitHub returned no installation token")
    return tok


def main() -> None:
    ap = argparse.ArgumentParser(description="Mint a 1-hour GitHub App installation token.")
    ap.add_argument("--config", type=Path,
                    default=Path(os.environ.get("EXSCRIPTOR_APP_CONFIG", str(DEFAULT_CONFIG))))
    args = ap.parse_args()
    app_id, inst_id, key_path = load_config(args.config)
    mode = key_path.stat().st_mode & 0o777
    if mode & 0o077:
        print(f"warning: {key_path} has mode {oct(mode)}; tighten with `chmod 600 {key_path}`", file=sys.stderr)
    print(fetch_installation_token(app_id, inst_id, key_path))


if __name__ == "__main__":
    main()
