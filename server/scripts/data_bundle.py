"""Pack, validate, publish, rollback, and fetch the GeoSense data bundle.

Supports two durable retrieval/publishing modes:
  1. Private Azure Blob Storage via Managed Identity (AZURE_STORAGE_ACCOUNT_URL + AZURE_STORAGE_CONTAINER)
     - Publishes immutable versioned archives: bundles/geosense-data-<YYYYMMDDTHHMMSSZ>.tar.gz
     - Tracks bundles/latest.json and bundles/previous.json for zero-downtime rollback
     - Also updates geosense-data.tar.gz for backward-compatible DATA_BUNDLE_URL SAS fetchers
  2. HTTPS URLs via DATA_BUNDLE_URL (fallback / Render / GitHub Release)
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import sys
import tarfile
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SERVER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_ROOT))

from app.core.cities import CITIES, DATA_ROOT  # noqa: E402
from app.services.surfaces.housekeeping import referenced_files  # noqa: E402

MARKER = DATA_ROOT / ".bundle.json"
HISTORY_FILES = ("history_summary.json", "change_if.json", "seasons.json")
LATEST_POINTER_BLOB = "bundles/latest.json"
PREVIOUS_POINTER_BLOB = "bundles/previous.json"
CANONICAL_BLOB = "geosense-data.tar.gz"


def _city_files(cid: str) -> list[Path]:
    city = CITIES[cid]
    d = city.data_dir
    files: list[Path] = sorted((d / "boundaries").glob("*.geojson"))
    manifest = d / "surfaces" / "manifest.json"
    if manifest.exists():
        files.append(manifest)
        names = referenced_files(json.loads(manifest.read_text(encoding="utf-8")))
        for f in (d / "surfaces").rglob("*"):
            if f.is_file() and f.name in names and "cities" not in f.relative_to(d / "surfaces").parts:
                files.append(f)
    for rel in ("ml/ml_summary.json", *(f"history/{n}" for n in HISTORY_FILES)):
        if (d / rel).exists():
            files.append(d / rel)
    return files


def validate_archive(archive: Path) -> dict[str, Any]:
    """Validate tar.gz integrity, safe paths, bundle.json, and every city's manifest.json."""
    if not archive.exists() or archive.stat().st_size == 0:
        raise ValueError(f"Archive missing or empty: {archive}")
    with tarfile.open(archive, "r:gz") as tar:
        members = list(_safe_members(tar))
        files = {m.name: m.size for m in members if m.isfile()}
        if len(files) != sum(m.isfile() for m in members):
            raise ValueError("Archive contains duplicate file paths")
        names = set(files)
        if "bundle.json" not in names:
            raise ValueError("Archive missing bundle.json")
        meta = json.loads(tar.extractfile("bundle.json").read().decode("utf-8"))
        declared = meta.get("files")
        if declared is not None and declared != {name: size for name, size in files.items() if name != "bundle.json"}:
            raise ValueError("Archive files differ from the bundle inventory")
        for cid in meta.get("cities") or []:
            candidates = [f"cities/{cid}/surfaces/manifest.json", f"{cid}/surfaces/manifest.json"]
            if cid == "mumbai":
                candidates.insert(0, "surfaces/manifest.json")
            mpath = next((c for c in candidates if c in names), None)
            if not mpath:
                raise ValueError(f"Archive missing {candidates[0]} for city {cid}")
            mdata = json.loads(tar.extractfile(mpath).read().decode("utf-8"))
            if not isinstance(mdata.get("surfaces"), dict):
                raise ValueError(f"Invalid manifest structure in {mpath}")
            prefix = mpath.removesuffix("manifest.json")
            actual = {Path(name).name for name, size in files.items() if name.startswith(prefix) and size}
            missing = referenced_files(mdata) - actual
            if missing:
                raise ValueError(f"Missing or empty assets for {cid}: {', '.join(sorted(missing))}")
    return meta


def pack(out: Path, cities: list[str]) -> int:
    files: list[Path] = []
    for cid in cities:
        cf = _city_files(cid)
        surface_dir = CITIES[cid].data_dir / "surfaces"
        manifest = json.loads((surface_dir / "manifest.json").read_text(encoding="utf-8"))
        verified = {}
        for metric, record in manifest["surfaces"].items():
            for key, expected in (record.get("checksums") or {}).items():
                kind = key.removesuffix("_sha256")
                name = record.get(f"{kind}_filename")
                if not name:
                    legacy = (record.get("files") or {}).get(kind)
                    if legacy:
                        name = f"{metric.replace('_', '-')}/{legacy}"
                if not name:
                    raise ValueError(f"Missing filename for {cid}/{metric}/{key}")
                path = (surface_dir / name).resolve()
                if not path.is_relative_to(surface_dir.resolve()):
                    raise ValueError(f"Invalid artifact path for {cid}/{metric}/{key}")
                if path not in verified:
                    with path.open("rb") as stream:
                        verified[path] = hashlib.file_digest(stream, "sha256").hexdigest()
                if verified[path] != expected:
                    raise ValueError(f"Artifact checksum mismatch for {cid}/{metric}/{key}")
        print(f"{CITIES[cid].name}: {len(cf)} files, {sum(f.stat().st_size for f in cf) / 1e6:.1f} MB")
        files += cf
    extra = DATA_ROOT / "rag" / "retrieval_eval.json"
    if extra.exists():
        files.append(extra)
    meta = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "cities": cities,
        "files": {str(f.relative_to(DATA_ROOT)).replace("\\", "/"): f.stat().st_size for f in files},
    }
    meta_bytes = json.dumps(meta, indent=1).encode("utf-8")
    with tarfile.open(out, "w:gz", compresslevel=6) as tar:
        for f in files:
            tar.add(f, arcname=str(f.relative_to(DATA_ROOT)).replace("\\", "/"))
        ti = tarfile.TarInfo(name="bundle.json")
        ti.size = len(meta_bytes)
        ti.mtime = int(time.time())
        tar.addfile(ti, io.BytesIO(meta_bytes))
    validate_archive(out)
    h = hashlib.sha256(out.read_bytes()).hexdigest()
    print(f"-> {out} ({out.stat().st_size / 1e6:.1f} MB), sha256 {h}")
    return 0


def _blob_service():
    from azure.identity import DefaultAzureCredential
    from azure.storage.blob import BlobServiceClient

    conn = os.getenv("AZURE_STORAGE_CONNECTION_STRING", "").strip()
    account_url = os.getenv("AZURE_STORAGE_ACCOUNT_URL", "").strip()
    if conn:
        return BlobServiceClient.from_connection_string(conn)
    if account_url:
        in_azure = bool(os.getenv("IDENTITY_ENDPOINT") or os.getenv("MSI_ENDPOINT"))
        cred = DefaultAzureCredential(exclude_managed_identity_credential=not in_azure)
        return BlobServiceClient(account_url=account_url, credential=cred)
    return None


def publish_to_blob(archive: Path, *, container: str | None = None,
                    expected_base_blob: str | None = None, expected_base_sha256: str | None = None) -> dict[str, Any]:
    """Validate `archive`, upload versioned blob + update latest/previous pointers in private Blob Storage."""
    meta = validate_archive(archive)
    container = container or os.getenv("AZURE_STORAGE_CONTAINER", "geosense")
    service = _blob_service()
    if service is None:
        raise RuntimeError("Set AZURE_STORAGE_ACCOUNT_URL or AZURE_STORAGE_CONNECTION_STRING to publish to Blob")

    cc = service.get_container_client(container)
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    versioned_blob = f"bundles/geosense-data-{digest}.tar.gz"

    # Read current latest pointer before overwriting so we preserve rollback target
    prev_pointer = None
    latest_client = cc.get_blob_client(LATEST_POINTER_BLOB)
    latest_etag = None
    try:
        download = latest_client.download_blob()
        prev_bytes = download.readall()
        latest_etag = download.properties.etag
        prev_pointer = json.loads(prev_bytes.decode("utf-8"))
    except Exception:
        if expected_base_blob:
            raise RuntimeError("Cannot confirm the current production bundle pointer") from None
    already_current = (prev_pointer or {}).get("blob") == versioned_blob and prev_pointer.get("sha256") == digest
    if expected_base_blob and not already_current and ((prev_pointer or {}).get("blob") != expected_base_blob or
                              (expected_base_sha256 and (prev_pointer or {}).get("sha256") != expected_base_sha256)):
        raise RuntimeError("Production bundle changed since ingestion started")

    from azure.core import MatchConditions
    from azure.core.exceptions import ResourceExistsError

    version = cc.get_blob_client(versioned_blob)
    try:
        with archive.open("rb") as stream:
            version.upload_blob(stream, overwrite=False, metadata={"sha256": digest})
    except ResourceExistsError:
        pass
    props = version.get_blob_properties()
    if props.size != archive.stat().st_size or (props.metadata or {}).get("sha256") != digest:
        raise RuntimeError("Versioned blob does not match the staged archive")
    if expected_base_blob:
        # Blob metadata is supplied by the writer. Verify the stored bytes before
        # advancing the pointer, including when resuming an interrupted upload.
        remote_digest = hashlib.sha256()
        for chunk in version.download_blob(etag=props.etag, match_condition=MatchConditions.IfNotModified).chunks():
            remote_digest.update(chunk)
        if remote_digest.hexdigest() != digest:
            raise RuntimeError("Uploaded bundle checksum mismatch")
    if already_current:
        return prev_pointer

    if prev_pointer and not expected_base_blob:
        cc.get_blob_client(PREVIOUS_POINTER_BLOB).upload_blob(
            json.dumps(prev_pointer, indent=2).encode("utf-8"), overwrite=True
        )

    latest_pointer = {
        "blob": versioned_blob,
        "sha256": digest,
        "size_bytes": archive.stat().st_size,
        "created_at": meta.get("created_at"),
        "published_at": datetime.now(timezone.utc).isoformat(),
        "cities": meta.get("cities"),
        "previous_blob": prev_pointer.get("blob") if prev_pointer else None,
    }
    conditions = {}
    if expected_base_blob:
        conditions = {"etag": latest_etag, "match_condition": MatchConditions.IfNotModified}
    latest_client.upload_blob(json.dumps(latest_pointer, indent=2).encode("utf-8"), overwrite=True, **conditions)
    # Keep canonical geosense-data.tar.gz in sync for SAS URL consumers
    if not expected_base_blob:
        with archive.open("rb") as stream:
            cc.get_blob_client(CANONICAL_BLOB).upload_blob(stream, overwrite=True)

    print(f"Published versioned bundle: {versioned_blob} ({props.size / 1e6:.1f} MB, sha256={digest[:12]}...)")
    return latest_pointer


def rollback_blob(*, container: str | None = None, target_blob: str | None = None,
                  target_sha256: str | None = None, expected_current_sha256: str | None = None) -> dict[str, Any]:
    """Restore bundles/latest.json and geosense-data.tar.gz to the previous valid bundle."""
    container = container or os.getenv("AZURE_STORAGE_CONTAINER", "geosense")
    service = _blob_service()
    if service is None:
        raise RuntimeError("Set AZURE_STORAGE_ACCOUNT_URL or AZURE_STORAGE_CONNECTION_STRING")
    cc = service.get_container_client(container)
    if expected_current_sha256:
        if not target_blob or not target_sha256:
            raise ValueError("Guarded rollback requires an explicit target blob and checksum")
        latest = cc.get_blob_client(LATEST_POINTER_BLOB)
        current = latest.download_blob()
        pointer = json.loads(current.readall())
        if pointer.get("sha256") != expected_current_sha256:
            raise RuntimeError("Production bundle changed before rollback")

    if target_blob:
        restore_meta = {"blob": target_blob, "rolled_back_at": datetime.now(timezone.utc).isoformat()}
    else:
        prev_bytes = cc.get_blob_client(PREVIOUS_POINTER_BLOB).download_blob().readall()
        restore_meta = json.loads(prev_bytes.decode("utf-8"))
        restore_meta["rolled_back_at"] = datetime.now(timezone.utc).isoformat()

    blob_name = restore_meta["blob"]
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp) / "rollback.tar.gz"
        with tmp_path.open("wb") as f:
            cc.get_blob_client(blob_name).download_blob().readinto(f)
        validate_archive(tmp_path)
        if expected_current_sha256:
            from azure.core import MatchConditions
            with tmp_path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if digest != target_sha256:
                raise ValueError("Rollback archive checksum mismatch")
            restore_meta.update(sha256=digest, size_bytes=tmp_path.stat().st_size,
                                previous_blob=pointer.get("blob"))
            latest.upload_blob(json.dumps(restore_meta).encode("utf-8"), overwrite=True,
                               etag=current.properties.etag, match_condition=MatchConditions.IfNotModified)
            return restore_meta
        cc.get_blob_client(LATEST_POINTER_BLOB).upload_blob(
            json.dumps(restore_meta, indent=2).encode("utf-8"), overwrite=True
        )
        with tmp_path.open("rb") as f:
            cc.get_blob_client(CANONICAL_BLOB).upload_blob(f, overwrite=True)

    print(f"Rolled back latest bundle to: {blob_name}")
    return restore_meta


def _safe_members(tar: tarfile.TarFile):
    for m in tar.getmembers():
        p = Path(m.name)
        if p.is_absolute() or ".." in p.parts or not (m.isfile() or m.isdir()):
            raise SystemExit(f"refusing unsafe path in bundle: {m.name}")
        yield m


def _extract_validated(path: Path, source_label: str, extra_marker: dict[str, Any] | None = None) -> dict[str, Any]:
    meta = validate_archive(path)
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".bundle-stage-", dir=DATA_ROOT) as tmp:
        staged = Path(tmp)
        with tarfile.open(path, "r:gz") as tar:
            tar.extractall(staged, members=list(_safe_members(tar)), filter="data")
        files = sorted((p for p in staged.rglob("*") if p.is_file()), key=lambda p: p.name == "manifest.json")
        MARKER.unlink(missing_ok=True)
        for file in files:
            dest = DATA_ROOT / file.relative_to(staged)
            dest.parent.mkdir(parents=True, exist_ok=True)
            file.replace(dest)
        marker = {
            "source": source_label,
            "created_at": meta.get("created_at"),
            "cities": meta.get("cities"),
            **(extra_marker or {}),
        }
        marker_path = staged / ".marker"
        marker_path.write_text(json.dumps(marker, indent=2), encoding="utf-8")
        marker_path.replace(MARKER)
    return meta


def _fetch_from_blob(force: bool, *, expected_sha256: str | None = None, require_pointer: bool = False) -> bool:
    service = _blob_service()
    if service is None:
        return False
    container = os.getenv("AZURE_STORAGE_CONTAINER", "geosense")
    cc = service.get_container_client(container)
    blob_name = CANONICAL_BLOB
    pointer: dict[str, Any] = {}
    try:
        pointer = json.loads(cc.get_blob_client(LATEST_POINTER_BLOB).download_blob().readall().decode("utf-8"))
        blob_name = pointer.get("blob") or CANONICAL_BLOB
    except Exception:
        if expected_sha256 or require_pointer:
            raise RuntimeError("Cannot read the current bundle pointer") from None
    if (require_pointer or expected_sha256) and not (
        blob_name.startswith("bundles/") and re.fullmatch(r"[a-f0-9]{64}", pointer.get("sha256") or "")
    ):
        raise ValueError("Private bundle pointer must name a versioned archive with a checksum")
    if expected_sha256 and pointer.get("sha256") != expected_sha256:
        raise ValueError("Requested checksum differs from the current bundle pointer")

    if MARKER.exists() and not force:
        try:
            done = json.loads(MARKER.read_text(encoding="utf-8"))
            if pointer.get("sha256") and done.get("sha256") == pointer["sha256"]:
                print(f"Data bundle already up-to-date ({blob_name}).")
                return True
        except Exception:
            pass

    t = time.time()
    print(f"Downloading data bundle from Azure Blob ({container}/{blob_name}) via Managed Identity...")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "bundle.tar.gz"
        with path.open("wb") as f:
            cc.get_blob_client(blob_name).download_blob().readinto(f)
        if pointer.get("sha256"):
            got = hashlib.sha256(path.read_bytes()).hexdigest()
            if got != pointer["sha256"]:
                raise ValueError(f"Blob sha256 mismatch: {got} != {pointer['sha256']}")
        meta = _extract_validated(
            path,
            f"blob://{container}/{blob_name}",
            {"blob": blob_name, "sha256": pointer.get("sha256")},
        )
    print(f"Data bundle ready from Blob: {len(meta.get('files', {}))} files in {time.time() - t:.0f} s.")
    return True


def fetch(urls: list[str], force: bool = False) -> int:
    import requests

    if os.getenv("REQUIRE_VERSIONED_BUNDLE") == "1":
        if not _fetch_from_blob(force, require_pointer=True):
            raise RuntimeError("Required private Blob configuration unavailable")
        return 0

    # 1. Prefer private Azure Blob Storage via Managed Identity when configured
    if os.getenv("AZURE_STORAGE_ACCOUNT_URL", "").strip() or os.getenv("AZURE_STORAGE_CONNECTION_STRING", "").strip():
        try:
            if _fetch_from_blob(force):
                return 0
        except Exception as exc:
            print(f"  Azure Blob fetch failed ({exc}); falling back to DATA_BUNDLE_URL...")

    if not urls:
        print("No DATA_BUNDLE_URL set - using the data folder as it is.")
        return 0
    if MARKER.exists() and not force:
        done = json.loads(MARKER.read_text(encoding="utf-8"))
        if done.get("url") in urls or done.get("source") in urls:
            print(f"Data bundle already present ({done.get('created_at')}).")
            return 0
    last = None
    for url in urls:
        try:
            t = time.time()
            print(f"Downloading data bundle from {url.split('?')[0]} ...")
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "bundle.tar.gz"
                with requests.get(url, stream=True, timeout=(15, 300)) as r:
                    r.raise_for_status()
                    with path.open("wb") as f:
                        for chunk in r.iter_content(1 << 20):
                            f.write(chunk)
                meta = _extract_validated(path, url, {"url": url})
            print(f"Data bundle ready: {len(meta.get('files', {}))} files in {time.time() - t:.0f} s.")
            return 0
        except Exception as exc:
            last = exc
            print(f"  failed: {exc}")
    print(f"No data bundle could be fetched ({last}); starting with the data folder as it is.")
    return 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pack")
    p.add_argument("--out", type=Path, default=Path("geosense-data.tar.gz"))
    p.add_argument("--city", action="append", choices=sorted(CITIES))

    pub = sub.add_parser("publish")
    pub.add_argument("--out", type=Path, default=Path("geosense-data.tar.gz"))
    pub.add_argument("--city", action="append", choices=sorted(CITIES))

    rb = sub.add_parser("rollback")
    rb.add_argument("--blob", default=None)
    rb.add_argument("--sha256")
    rb.add_argument("--expected-current-sha256")

    f = sub.add_parser("fetch")
    f.add_argument("--url", action="append")
    f.add_argument("--force", action="store_true")

    a = ap.parse_args()
    if a.cmd == "pack":
        cities = a.city or [c for c in CITIES if (CITIES[c].data_dir / "surfaces" / "manifest.json").exists()]
        return pack(a.out, cities)
    if a.cmd == "publish":
        cities = a.city or [c for c in CITIES if (CITIES[c].data_dir / "surfaces" / "manifest.json").exists()]
        rc = pack(a.out, cities)
        if rc:
            return rc
        publish_to_blob(a.out)
        return 0
    if a.cmd == "rollback":
        if bool(a.sha256) != bool(a.expected_current_sha256):
            rb.error("Use both checksum arguments for guarded rollback")
        rollback_blob(target_blob=a.blob, target_sha256=a.sha256,
                      expected_current_sha256=a.expected_current_sha256)
        return 0
    urls = a.url or [u.strip() for u in os.getenv("DATA_BUNDLE_URL", "").split(",") if u.strip()]
    return fetch(urls, a.force)


if __name__ == "__main__":
    raise SystemExit(main())
