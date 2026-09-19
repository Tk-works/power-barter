"""
Per-node key loading for the gateway's secure_frame.py (Stage 8b.4).

Mirrors firmware/include/security_keys.h.example's own philosophy exactly:
a placeholder template is committed so the expected layout is documented
without real key material ever entering git history, and loading fails
loudly rather than silently proceeding under an all-zero key if the real
file is missing or still has placeholders in it - see that file's own
comments and SECURITY.md section 3.

One JSON file rather than one constant pair, because the gateway - unlike
a single node's firmware - talks to every node in the community and needs
a different key pair per node_id, not just one.

Deliberately does NOT fall back to permissive behaviour on any failure
here. A missing or invalid keys file means secured (v3) traffic cannot be
processed - see IngestService's request-time failure mode - but it must
never mean secured traffic gets treated as if it were trusted anyway.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

AES128_KEY_SIZE = 16
PLACEHOLDER_KEY = bytes(AES128_KEY_SIZE)  # all-zero, matches security_keys.h.example

ENV_KEYS_PATH = "POWERBARTER_GATEWAY_KEYS"
DEFAULT_KEYS_PATH = "gateway/keys.json"


class KeysNotConfigured(RuntimeError):
    """
    Raised when the keys file is missing, unreadable, or still carries a
    placeholder value. Loud failure by design - see module docstring. This
    is a RuntimeError, not a plain Exception, specifically so an
    unconfigured-keys condition at startup is unmistakably a configuration
    problem rather than a data problem (which is what gateway.packet.
    PacketError, a ValueError subclass, signals for a bad frame).
    """


@dataclass(frozen=True)
class NodeKeys:
    k_enc: bytes
    k_mac: bytes


class KeyStore:
    """
    Loaded once (normally at backend startup); node_id -> NodeKeys lookup
    thereafter. Construct directly from a dict in tests; use from_file() in
    application startup.
    """

    def __init__(self, keys: Dict[int, NodeKeys]) -> None:
        self._keys = keys

    def get(self, node_id: int) -> Optional[NodeKeys]:
        return self._keys.get(node_id)

    def __len__(self) -> int:
        return len(self._keys)

    @classmethod
    def from_file(cls, path: Optional[str] = None) -> "KeyStore":
        """
        Reads a JSON file shaped like gateway/keys.example.json:
        {"<node_id>": {"k_enc": "<32 hex chars>", "k_mac": "<32 hex chars>"}, ...}

        Raises KeysNotConfigured - not a generic exception - for every
        failure mode: file missing, malformed JSON, a placeholder key left
        unreplaced, or k_enc == k_mac (the exact key-separation failure
        SECURITY.md section 3 exists to prevent, and one that would not be
        caught by any round-trip test since everything still "works").
        """
        path = path or os.environ.get(ENV_KEYS_PATH, DEFAULT_KEYS_PATH)
        p = Path(path)
        if not p.exists():
            raise KeysNotConfigured(
                f"gateway keys file not found at {path!r}. Copy "
                f"gateway/keys.example.json to that path and fill in real "
                f"per-node keys matching each node's own "
                f"firmware/include/security_keys.h - see SECURITY.md section 3."
            )

        try:
            raw = json.loads(p.read_text())
        except json.JSONDecodeError as exc:
            raise KeysNotConfigured(f"gateway keys file at {path!r} is not valid JSON: {exc}")

        keys: Dict[int, NodeKeys] = {}
        for node_id_str, entry in raw.items():
            if node_id_str.startswith("_"):
                continue  # e.g. "_comment" in the example template

            try:
                node_id = int(node_id_str)
                k_enc = bytes.fromhex(entry["k_enc"])
                k_mac = bytes.fromhex(entry["k_mac"])
            except (ValueError, KeyError, TypeError) as exc:
                raise KeysNotConfigured(
                    f"gateway keys file at {path!r}: malformed entry for "
                    f"{node_id_str!r} ({exc})"
                )

            if len(k_enc) != AES128_KEY_SIZE or len(k_mac) != AES128_KEY_SIZE:
                raise KeysNotConfigured(
                    f"node {node_id}: keys must be {AES128_KEY_SIZE} bytes "
                    f"(32 hex chars) each"
                )
            if k_enc == PLACEHOLDER_KEY or k_mac == PLACEHOLDER_KEY:
                raise KeysNotConfigured(
                    f"node {node_id} still has a placeholder (all-zero) key "
                    f"in {path!r} - replace it with a real key before use."
                )
            if k_enc == k_mac:
                raise KeysNotConfigured(
                    f"node {node_id}: k_enc and k_mac must be different keys "
                    f"- see SECURITY.md section 3 on key separation."
                )
            keys[node_id] = NodeKeys(k_enc=k_enc, k_mac=k_mac)

        return cls(keys)
