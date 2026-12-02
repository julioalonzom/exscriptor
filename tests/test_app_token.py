"""scripts/app_token.py: RS256 JWT signing and config validation for the GitHub App."""
import base64
import importlib.util
import json
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "app_token.py"
spec = importlib.util.spec_from_file_location("app_token", SCRIPT)
app_token = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app_token)


def test_build_jwt_signs_verifiable_rs256_token_and_loads_config(tmp_path):
    priv = tmp_path / "private-key.pem"
    pub = tmp_path / "public-key.pem"
    subprocess.run(["openssl", "genrsa", "-out", str(priv), "2048"], check=True, capture_output=True)
    subprocess.run(["openssl", "rsa", "-in", str(priv), "-pubout", "-out", str(pub)], check=True, capture_output=True)

    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({
        "app_id": "999001",
        "installation_id": "888002",
        "private_key_path": str(priv),
    }))
    app_id, inst_id, key_path = app_token.load_config(cfg)
    assert (app_id, inst_id, key_path) == ("999001", "888002", priv)

    token = app_token.build_jwt(app_id, key_path, now=1_700_000_000)
    header_b64, payload_b64, sig_b64 = token.split(".")
    pad = lambda s: s + "=" * (-len(s) % 4)
    assert json.loads(base64.urlsafe_b64decode(pad(header_b64))) == {"alg": "RS256", "typ": "JWT"}
    assert json.loads(base64.urlsafe_b64decode(pad(payload_b64))) == {
        "iat": 1_699_999_940,
        "exp": 1_700_000_540,
        "iss": "999001",
    }

    sig_file = tmp_path / "sig.bin"
    sig_file.write_bytes(base64.urlsafe_b64decode(pad(sig_b64)))
    verify = subprocess.run(
        ["openssl", "dgst", "-sha256", "-verify", str(pub), "-signature", str(sig_file)],
        input=f"{header_b64}.{payload_b64}".encode("ascii"),
        capture_output=True,
    )
    assert verify.returncode == 0, verify.stderr.decode(errors="replace")


def test_ssl_context_loads_ca_certs():
    ctx = app_token.ssl_context()
    assert ctx.cert_store_stats()["x509_ca"] > 0
