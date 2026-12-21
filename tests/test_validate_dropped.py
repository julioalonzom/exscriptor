"""A dry run the gateway or the network cut short is not a defect of the batch."""
import http.client
import io
import urllib.error

from exscriptor import validate


def test_a_dropped_connection_is_retried_and_an_unfinished_dry_run_says_so(monkeypatch):
    """Online preflights failed whole rebuilds on RemoteDisconnected, and a 524 on a
    429-text batch read like a refusal (2026-12)."""
    calls = []
    monkeypatch.setattr(validate.time, "sleep", lambda s: None)

    def answer(*errors):
        queue = list(errors)

        def urlopen(req, timeout):
            calls.append(1)
            if queue:
                raise queue.pop(0)
            return io.BytesIO(b'{"valid": true}')
        monkeypatch.setattr(validate.https, "urlopen", urlopen)
        calls.clear()
        return validate.validate_manifest({}, api="http://x", token="stci_t")

    drop = http.client.RemoteDisconnected("Remote end closed connection without response")
    assert answer(drop, urllib.error.URLError(ConnectionResetError()))["status"] == "ok" and len(calls) == 3
    assert answer(drop, drop, drop)["status"] == "offline" and len(calls) == 3
    for error in (urllib.error.HTTPError("u", 524, "timeout", {}, io.BytesIO(b"")), TimeoutError("timed out")):
        got = answer(error)
        assert got["status"] == "offline" and "did not finish" in got["reason"] and len(calls) == 1
