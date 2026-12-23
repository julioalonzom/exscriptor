"""Content-addressed incremental cache for exscriptor pipelines.

Stores pure per-unit (per-section, per-page, per-row) computed results under
``<work>/tmp/`` (gitignored) so local edits re-evaluate only the changed units
and their exact dependencies while guaranteeing bit-for-bit identical output to
a cold ``--no-cache`` run.

Safety invariants:
  * Every cache file is namespaced by ``release.identity()`` and
    ``CACHE_VERSION``: any change to exscriptor code invalidates the cache
    automatically.
  * Keys hash the exact content and configuration inputs for that unit.
  * Writes are atomic (temp file + ``os.replace``) and silent on read-only or
    missing parents; corrupt cache files are discarded and rebuilt cleanly.
  * Unseen keys are pruned per bucket so cache files stay bounded to active
    sections/pages.

A per-unit computation goes through ``memo`` (``findings`` for a gate).
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from exscriptor import release

CACHE_VERSION = 1


def hash_str(text: str) -> str:
    """Fast 128-bit content digest of a string."""
    return hashlib.blake2b(text.encode("utf-8"), digest_size=16).hexdigest()


def hash_bytes(data: bytes) -> str:
    """Fast 128-bit content digest of raw bytes."""
    return hashlib.blake2b(data, digest_size=16).hexdigest()


def hash_obj(obj: Any) -> str:
    """Deterministic 128-bit digest of a JSON-serializable structure."""
    return hash_str(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


class Store:
    """Bucketed JSON key-value cache bound to a single exscriptor release."""

    def __init__(self, path: Path | None, *, enabled: bool = True, version: int = CACHE_VERSION,
                 identity: str | None = None):
        self.path = path if enabled else None
        self.enabled = enabled and path is not None
        self.version = version
        self.identity = release.identity() if identity is None else identity
        self.buckets: dict[str, dict[str, Any]] = {}
        self.dirty = False
        self.hits = 0
        self.misses = 0
        if self.enabled and self.path is not None and self.path.is_file():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if (isinstance(raw, dict)
                        and raw.get("version") == self.version
                        and raw.get("exscriptor") == self.identity
                        and isinstance(raw.get("buckets"), dict)):
                    self.buckets = {
                        k: v for k, v in raw["buckets"].items() if isinstance(v, dict)
                    }
            except (OSError, ValueError):
                self.buckets = {}

    def get(self, bucket: str, key: str, default: Any = None) -> Any:
        if not self.enabled:
            return default
        b = self.buckets.get(bucket)
        if b is not None and key in b:
            self.hits += 1
            return b[key]
        self.misses += 1
        return default

    def has(self, bucket: str, key: str) -> bool:
        return self.enabled and key in self.buckets.get(bucket, {})

    def set(self, bucket: str, key: str, value: Any) -> None:
        if not self.enabled:
            return
        b = self.buckets.setdefault(bucket, {})
        if b.get(key) != value or key not in b:
            b[key] = value
            self.dirty = True

    def prune(self, bucket: str, live_keys: set[str]) -> None:
        if not self.enabled:
            return
        b = self.buckets.get(bucket)
        if not b:
            return
        dead = [k for k in b if k not in live_keys]
        if dead:
            for k in dead:
                del b[k]
            self.dirty = True

    def save(self) -> None:
        if not self.enabled or not self.dirty or self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "version": self.version,
                "exscriptor": self.identity,
                "buckets": self.buckets,
            }
            tmp = self.path.with_name(f".{self.path.name}.{os.getpid()}.tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            os.replace(tmp, self.path)
            self.dirty = False
        except OSError:
            pass


def memo(store: Store | None, bucket: str, units, compute, config: Any = None) -> list:
    """``[compute(*u) for u in units]``, each result kept under the hash of its own arguments.

    The arguments are the key, so a caller cannot leave out one the result depends on;
    ``config`` is what every unit also depends on (an allow list, a lexicon's hash).
    Arguments and results are JSON. Keys no unit used are pruned."""
    if store is None or not store.enabled:
        return [compute(*u) for u in units]
    cfg, out, live = hash_obj(config), [], set()
    for u in units:
        key = hash_obj([cfg, *u])
        live.add(key)
        hit = store.get(bucket, key)
        if hit is None:
            hit = compute(*u)
            store.set(bucket, key, hit)
        out.append(hit)
    store.prune(bucket, live)
    return out


def findings(store: Store | None, bucket: str, units, compute, config: Any = None) -> list[str]:
    """``memo`` for a gate: every unit's findings, in one list."""
    return [f for found in memo(store, bucket, units, compute, config) for f in found]
