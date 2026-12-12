"""Content-addressed, append-only evidence ledger.

Each event is an O_EXCL-created file chained to the preceding event hash. Blobs
are content addressed. Existing bytes are never opened for writing.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
import hashlib
import json
import os


def canonical_json(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class LedgerError(RuntimeError):
    pass


class EvidenceLedger:
    def __init__(self, root: Path, *, create: bool = True):
        self.root = Path(root)
        self.events = self.root / "events"
        self.blobs = self.root / "blobs"
        if create:
            self.root.mkdir(parents=True, exist_ok=False)
            self.events.mkdir()
            self.blobs.mkdir()
        elif not self.events.is_dir() or not self.blobs.is_dir():
            raise LedgerError(f"not a ledger: {self.root}")

    @staticmethod
    def _exclusive_write(path: Path, data: bytes) -> None:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
        except Exception:
            raise

    def add_blob(self, data: bytes, *, media_type: str) -> dict[str, Any]:
        digest = sha256_bytes(data)
        path = self.blobs / digest
        if path.exists():
            if path.read_bytes() != data:
                raise LedgerError(f"hash collision at {path}")
        else:
            self._exclusive_write(path, data)
        return {"sha256": digest, "bytes": len(data), "media_type": media_type}

    def add_json_blob(self, value: Any) -> dict[str, Any]:
        return self.add_blob(canonical_json(value), media_type="application/json")

    def append(self, event_type: str, payload: Any) -> dict[str, Any]:
        existing = sorted(self.events.glob("*.json"))
        seq = len(existing) + 1
        prev = None
        if existing:
            prev_bytes = existing[-1].read_bytes()
            prev = sha256_bytes(prev_bytes)
        event = {"seq": seq, "event_type": event_type, "prev_event_sha256": prev, "payload": payload}
        data = canonical_json(event)
        digest = sha256_bytes(data)
        self._exclusive_write(self.events / f"{seq:06d}_{digest}.json", data)
        # Required portable stream view. This is the only append-opened file;
        # canonical per-event files above remain the authoritative chain.
        # The stream must remain appendable for the episode lifetime. Integrity
        # is enforced by the immutable chained event files and verified below.
        ndjson_fd = os.open(self.root / "events.ndjson", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        with os.fdopen(ndjson_fd, "ab") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        return {"seq": seq, "event_sha256": digest}

    def write_artifact(self, relative: str, data: bytes) -> dict[str, Any]:
        path = Path(relative)
        if path.is_absolute() or ".." in path.parts or not path.parts:
            raise LedgerError(f"unsafe artifact path: {relative!r}")
        destination = self.root / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        self._exclusive_write(destination, data)
        return {
            "path": relative,
            "sha256": sha256_bytes(data),
            "bytes": len(data),
        }

    def write_json_artifact(self, relative: str, value: Any) -> dict[str, Any]:
        return self.write_artifact(relative, canonical_json(value))

    def seal(self, result: Any) -> dict[str, Any]:
        if (self.root / "seal.json").exists():
            raise LedgerError("ledger is already sealed")
        ref = self.add_json_blob(result)
        event = self.append("episode.sealed", {"result": ref})
        seal = {"result": ref, "terminal_event": event}
        self._exclusive_write(self.root / "seal.json", canonical_json(seal))
        return seal

    def verify(self) -> dict[str, Any]:
        def verify_artifact_refs(value: Any) -> None:
            if isinstance(value, dict):
                if {"path", "sha256", "bytes"}.issubset(value):
                    rel = Path(value["path"])
                    if rel.is_absolute() or ".." in rel.parts:
                        raise LedgerError(f"unsafe artifact reference: {value['path']}")
                    artifact = self.root / rel
                    if not artifact.is_file():
                        raise LedgerError(f"referenced artifact missing: {value['path']}")
                    data = artifact.read_bytes()
                    if len(data) != value["bytes"] or sha256_bytes(data) != value["sha256"]:
                        raise LedgerError(f"referenced artifact hash mismatch: {value['path']}")
                for child in value.values():
                    verify_artifact_refs(child)
            elif isinstance(value, list):
                for child in value:
                    verify_artifact_refs(child)

        prev = None
        count = 0
        for expected, path in enumerate(sorted(self.events.glob("*.json")), start=1):
            data = path.read_bytes()
            digest = sha256_bytes(data)
            if path.name != f"{expected:06d}_{digest}.json":
                raise LedgerError(f"event filename/hash mismatch: {path.name}")
            event = json.loads(data)
            if event.get("seq") != expected or event.get("prev_event_sha256") != prev:
                raise LedgerError(f"broken event chain at {path.name}")
            prev = digest
            verify_artifact_refs(event.get("payload"))
            count += 1
        ndjson = self.root / "events.ndjson"
        if count and not ndjson.is_file():
            raise LedgerError("events.ndjson missing")
        if ndjson.is_file():
            stream_events = [json.loads(line) for line in ndjson.read_bytes().splitlines()]
            file_events = [json.loads(path.read_bytes()) for path in sorted(self.events.glob("*.json"))]
            if stream_events != file_events:
                raise LedgerError("events.ndjson differs from authoritative event files")
        for path in self.blobs.iterdir():
            if not path.is_file() or path.name != sha256_bytes(path.read_bytes()):
                raise LedgerError(f"blob hash mismatch: {path}")
        seal_path = self.root / "seal.json"
        sealed = seal_path.exists()
        if sealed:
            seal = json.loads(seal_path.read_bytes())
            result_path = self.blobs / seal["result"]["sha256"]
            if not result_path.is_file():
                raise LedgerError("sealed result blob missing")
            if seal["terminal_event"]["event_sha256"] != prev:
                raise LedgerError("seal does not point to terminal event")
            verify_artifact_refs(json.loads(result_path.read_bytes()))
        return {"events": count, "blobs": len(list(self.blobs.iterdir())), "sealed": sealed, "head": prev}
