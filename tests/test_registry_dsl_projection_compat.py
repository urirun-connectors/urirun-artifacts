"""Verify wellmanifest.registry/projection/v1 + SHA-256 sidecar verification compatibility in urirun-artifacts."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest


class RegistryProjectionError(RuntimeError):
    """Fail-closed verification error for compiled registry projections."""


def verify_projection_sidecar(projection_path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    meta_path = Path(f"{projection_path}.meta.json")
    if not projection_path.is_file() or not meta_path.is_file():
        raise RegistryProjectionError("REG-MISSING-001: missing projection or sidecar")
    if projection_path.is_symlink() or meta_path.is_symlink():
        raise RegistryProjectionError("REG-SYMLINK-001: symlink forbidden")

    raw = projection_path.read_bytes()
    doc = json.loads(raw.decode("utf-8"))
    meta = json.loads(meta_path.read_text(encoding="utf-8"))

    if doc.get("schema") != "wellmanifest.registry/projection/v1":
        raise RegistryProjectionError("REG-SCHEMA-001: unexpected projection schema")
    if meta.get("schema") != "wellmanifest.registry/sidecar/v1":
        raise RegistryProjectionError("REG-SCHEMA-002: unexpected sidecar schema")
    if doc.get("authority") != "catalog_only_no_execution_grant" or doc.get("grants_execution_authority") is not False:
        raise RegistryProjectionError("REG-AUTH-001: projection cannot grant execution authority")

    actual_sha = f"sha256:{hashlib.sha256(raw).hexdigest()}"
    if meta.get("artifactSha256") != actual_sha:
        raise RegistryProjectionError("REG-DRIFT-001: artifactSha256 mismatch")
    if meta.get("specSha256") != doc.get("spec_sha256"):
        raise RegistryProjectionError("REG-DRIFT-002: specSha256 mismatch")
    return doc, meta


def _write_projection(base: Path, *, tamper: bool = False, grant_auth: bool = False) -> Path:
    spec_sha = "sha256:" + ("c" * 64)
    doc = {
        "schema": "wellmanifest.registry/projection/v1",
        "target_schema": "wellmanifest.poa/registry/v1",
        "authority": "catalog_only_no_execution_grant",
        "grants_execution_authority": grant_auth,
        "spec_sha256": spec_sha,
        "entries": [
            {
                "id": "artifact_store",
                "uri": "proc://urirun/artifacts/store/v1",
                "effects": ["read"],
                "content_sha256": "sha256:" + ("d" * 64),
            }
        ],
    }
    proj_path = base / "artifacts-registry.json"
    raw = (json.dumps(doc, indent=2) + "\n").encode("utf-8")
    proj_path.write_bytes(raw)
    meta = {
        "schema": "wellmanifest.registry/sidecar/v1",
        "artifactSha256": f"sha256:{hashlib.sha256(raw).hexdigest()}",
        "specSha256": spec_sha,
    }
    Path(f"{proj_path}.meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    if tamper:
        proj_path.write_bytes(raw + b" ")
    return proj_path


def test_valid_projection_sidecar_passes(tmp_path: Path) -> None:
    proj = _write_projection(tmp_path)
    doc, meta = verify_projection_sidecar(proj)
    assert doc["entries"][0]["id"] == "artifact_store"
    assert meta["schema"] == "wellmanifest.registry/sidecar/v1"


def test_projection_rejects_tamper_and_authority_escalation(tmp_path: Path) -> None:
    (tmp_path / "drift").mkdir()
    with pytest.raises(RegistryProjectionError, match="REG-DRIFT-001"):
        verify_projection_sidecar(_write_projection(tmp_path / "drift", tamper=True))

    (tmp_path / "auth").mkdir()
    with pytest.raises(RegistryProjectionError, match="REG-AUTH-001"):
        verify_projection_sidecar(_write_projection(tmp_path / "auth", grant_auth=True))
