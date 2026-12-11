"""Licence premium `nws-prem-` v3 — vérificateur Ed25519 (Tâche 1)."""

from __future__ import annotations

import base64
import datetime
import json

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from core import license as lic

PREFIX = "nws-prem-"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _payload(**overrides) -> dict:
    payload = {
        "exp": None,
        "f": ["rag", "deepsearch"],
        "fp": None,
        "id": "client-demo",
        "n": "",
        "p": "nws",
        "v": 3,
    }
    payload.update(overrides)
    return payload


def _sign(private_key: Ed25519PrivateKey, payload: dict) -> str:
    body = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    payload_b64 = _b64url(body)
    signature = private_key.sign(payload_b64.encode("ascii"))
    return PREFIX + payload_b64 + "." + _b64url(signature)


def _public_b64(private_key: Ed25519PrivateKey) -> str:
    der = private_key.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return base64.b64encode(der).decode("ascii")


def test_valid_key_signature_and_payload():
    key = Ed25519PrivateKey.generate()
    signed = _sign(key, _payload())
    assert lic.verify_signature(signed, _public_b64(key)) is True
    payload = lic.parse_payload(signed)
    assert payload is not None
    assert payload["v"] == 3 and payload["p"] == "nws"
    assert payload["f"] == ["rag", "deepsearch"]


def test_tampered_payload_is_rejected():
    key = Ed25519PrivateKey.generate()
    signed = _sign(key, _payload())
    head, sig = signed.rsplit(".", 1)
    forged_body = _b64url(
        json.dumps(
            _payload(id="intruder"), sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
    )
    forged = PREFIX + forged_body + "." + sig
    assert lic.verify_signature(forged, _public_b64(key)) is False


def test_expiration():
    now = datetime.datetime(2026, 12, 11, tzinfo=datetime.timezone.utc)
    assert lic.is_expired({"exp": None}, now) is False
    assert lic.is_expired({"exp": "2020-01-01T00:00:00Z"}, now) is True
    assert lic.is_expired({"exp": "2030-01-01T00:00:00Z"}, now) is False
    assert lic.is_expired({"exp": "not-a-date"}, now) is True


def test_features():
    payload = _payload(f=["rag"])
    assert lic.has_feature(payload, "rag") is True
    assert lic.has_feature(payload, "deepsearch") is False


def test_fingerprint_optional():
    assert lic.fingerprint_matches(_payload(fp=None), "abc") is True
    assert lic.fingerprint_matches(_payload(fp="abc"), "abc") is True
    assert lic.fingerprint_matches(_payload(fp="abc"), "def") is False
    assert lic.fingerprint_matches(_payload(fp="abc"), None) is False


def test_invalid_format():
    assert lic.parse_payload("cetas-byok-xxx") is None
    assert lic.parse_payload("nws-prem-") is None
    assert lic.parse_payload("nws-prem-abc") is None
    assert lic.parse_payload("nws-prem-abc.def") is None
    assert lic.parse_payload(_sign_other_product()) is None


def _sign_other_product() -> str:
    key = Ed25519PrivateKey.generate()
    return _sign(key, _payload(p="cetas"))


def test_hash_key_is_sha256_hex():
    h = lic.hash_key("nws-prem-abc.def")
    assert len(h) == 64 and all(c in "0123456789abcdef" for c in h)
    assert lic.hash_key("nws-prem-abc.def") == h


def test_instance_fingerprint_is_stable():
    first = lic.instance_fingerprint()
    second = lic.instance_fingerprint()
    assert len(first) == 64
    assert all(c in "0123456789abcdef" for c in first)
    assert first == second
