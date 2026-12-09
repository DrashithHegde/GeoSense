from datetime import datetime, timedelta, timezone
import json
from unittest.mock import MagicMock, Mock

import pytest
import requests

from scripts.run_azure_job import (
    _require_composite_aqi,
    _require_fresh_aqi,
    _trigger_backend_reload,
    _verify_aqi_artifacts,
    _verify_publication_log,
    _verify_published_aqi,
)


def test_station_eligibility_rejects_bad_inputs_and_counts_each_location_once():
    from app.services.surfaces.aqi_station_surface import eligible_stations

    now = datetime.now(timezone.utc)
    station = {"station_id": 3, "lat": 19, "lon": 73, "observed_at": now,
               "aqi": 80, "is_cpcb_mpcb": True}
    valid, rejected = eligible_stations([
        {**station, "observed_at": now - timedelta(hours=1)}, station,
        {**station, "lat": float("nan")}, {**station, "aqi": float("inf")},
        {**station, "observed_at": "invalid"}, {**station, "observed_at": now + timedelta(seconds=5)},
    ], now)
    assert [point["observed_at"] for point in valid] == [now]
    assert len(rejected) == 5


def test_prepare_refuses_database_tasks_even_with_data_dir(monkeypatch, tmp_path):
    from scripts import run_azure_job
    monkeypatch.setenv("GEOSENSE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("sys.argv", ["run_azure_job", "--prepare", "--only", "ml"])
    with pytest.raises(SystemExit) as rejected:
        run_azure_job.main()
    assert rejected.value.code == 2


def test_publication_requires_fresh_supported_aqi():
    timestamp = datetime.now(timezone.utc).isoformat()
    stations = [{"observed_at": timestamp, "station_id": i} for i in range(3)]
    record = {"generation_status": "generated", "stations": stations,
              "coverage": {"supported_pixels": 1}}
    _require_fresh_aqi(record)
    expired = (datetime.now(timezone.utc) - timedelta(hours=49)).isoformat()
    for change in ({"stations": [*stations[:2], {"observed_at": expired}]}, {"stations": stations[:2]},
                   {"coverage": {"supported_pixels": 0}},
                   {"generation_status": "insufficient_coverage"}):
        with pytest.raises(RuntimeError, match="fresh publishable"):
            _require_fresh_aqi({**record, **change})


def test_aqi_publication_requires_composite_with_matching_air_source():
    aqi = {"source_timestamp": "2026-12-08T00:00:00Z"}
    composite = {"generation_status": "generated", "inputs_used": ["heat", "air"],
                 "air_source_timestamp": aqi["source_timestamp"]}
    _require_composite_aqi(aqi, composite)
    for changes in ({"air_source_timestamp": None}, {"air_source_timestamp": "old"},
                    {"inputs_used": ["surface", "heat"]}, {"generation_status": "failed"}):
        with pytest.raises(RuntimeError, match="freshly generated AQI"):
            _require_composite_aqi(aqi, {**composite, **changes})


def test_publication_audit_requires_matching_checksum(monkeypatch):
    from app import database

    engine = MagicMock()
    monkeypatch.setattr(database, "engine", engine)
    row = engine.connect.return_value.__enter__.return_value.execute.return_value.one_or_none
    row.return_value = ("succeeded", "bundles/release", "correct")
    _verify_publication_log(1, "bundles/release", "correct")
    with pytest.raises(RuntimeError, match="audit record"):
        _verify_publication_log(1, "bundles/release", "other")


def test_aqi_artifact_gate_detects_tampering(tmp_path):
    import hashlib

    record = {"checksums": {}}
    for kind in ("geotiff", "sharp_png", "glow_png", "halo_png"):
        artifact = tmp_path / kind
        artifact.write_bytes(kind.encode())
        record[f"{kind}_filename"] = artifact.name
        record["checksums"][f"{kind}_sha256"] = hashlib.sha256(kind.encode()).hexdigest()
    _verify_aqi_artifacts(record, tmp_path)
    (tmp_path / "glow_png").write_bytes(b"tampered")
    with pytest.raises(RuntimeError, match="checksum mismatch: glow_png"):
        _verify_aqi_artifacts(record, tmp_path)


def test_satellite_probe_uses_default_earth_engine_auth(monkeypatch):
    import ee
    from gee import gee_client
    from scripts import run_azure_job

    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.delenv("GEE_SERVICE_ACCOUNT_JSON", raising=False)
    monkeypatch.setattr(run_azure_job.Path, "home", lambda: pytest.fail("Runner must delegate credential lookup to Earth Engine"))
    initialize = Mock()
    monkeypatch.setattr(gee_client, "initialize_ee", initialize)
    monkeypatch.setattr(
        "app.services.municipality_boundaries.get_study_region_bounds", lambda: (72, 18, 73, 19)
    )
    monkeypatch.setattr(ee.Geometry, "Rectangle", Mock())
    collection = Mock()
    collection.filterBounds.return_value.filterDate.return_value.size.return_value.getInfo.return_value = 0
    monkeypatch.setattr(ee, "ImageCollection", Mock(return_value=collection))
    assert run_azure_job._check_new_satellite_imagery("mumbai", "ndvi") == (False, None, "0 scenes in last 14d")
    initialize.assert_called_once_with()


def test_satellite_probe_skips_indices_with_existing_ndmi(monkeypatch):
    import ee
    from scripts import run_azure_job

    monkeypatch.setattr(run_azure_job, "_bootstrap_gee_credentials", Mock())
    monkeypatch.setattr("gee.gee_client.initialize_ee", Mock())
    monkeypatch.setattr(
        "app.services.municipality_boundaries.get_study_region_bounds", lambda: (72, 18, 73, 19)
    )
    monkeypatch.setattr(ee.Geometry, "Rectangle", Mock())
    collection = Mock()
    filtered = collection.filterBounds.return_value.filterDate.return_value
    filtered.size.return_value.getInfo.return_value = 1
    filtered.aggregate_max.return_value.getInfo.return_value = 1796601600000
    monkeypatch.setattr(ee, "ImageCollection", Mock(return_value=collection))
    manifest = Mock(return_value={"source_period": {"end": "2026-12-08"}})
    monkeypatch.setattr(run_azure_job, "_manifest_record", manifest)

    has_new, _, reason = run_azure_job._check_new_satellite_imagery("mumbai", "indices")

    assert not has_new
    assert "before existing window end" in reason
    manifest.assert_called_once_with("mumbai", "ndmi")


def test_reload_requires_expected_bundle_and_retries_stale_ack(monkeypatch):
    monkeypatch.setenv("BACKEND_RELOAD_URL", "https://example.test/api/admin/bundle/reload")
    post = Mock(side_effect=[
        Mock(json=lambda: {"status": "reloaded", "bundle": {"sha256": "old"}}),
        Mock(json=lambda: {"status": "reloaded", "bundle": {"sha256": "new"}}),
    ])
    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr("scripts.run_azure_job.time.sleep", Mock())
    _trigger_backend_reload("new")
    assert post.call_count == 2


def test_public_verifier_rejects_wrong_city_and_old_artifact(monkeypatch):
    monkeypatch.setenv("BACKEND_RELOAD_URL", "https://example.test/api/admin/bundle/reload")
    record = {"source_timestamp": "source", "generated_at": "new"}
    live = {**record, "city": "delhi", "available": True}
    monkeypatch.setattr(requests, "get", Mock(return_value=Mock(ok=True, json=lambda: live)))
    _verify_published_aqi("delhi", record)
    with pytest.raises(RuntimeError, match="generated city surface"):
        _verify_published_aqi("mumbai", record)
    live["generated_at"] = "old"
    with pytest.raises(RuntimeError, match="generated city surface"):
        _verify_published_aqi("delhi", record)


def test_shared_bundle_refuses_to_publish_over_a_different_baseline(monkeypatch, tmp_path):
    from scripts import data_bundle

    archive = tmp_path / "candidate.tar.gz"
    archive.write_bytes(b"fixture")
    monkeypatch.setattr(data_bundle, "validate_archive", lambda _: {})
    client = Mock()
    download = client.download_blob.return_value
    download.readall.return_value = json.dumps({"blob": "updated-by-another-run"}).encode()
    service = Mock()
    service.get_container_client.return_value.get_blob_client.return_value = client
    monkeypatch.setattr(data_bundle, "_blob_service", lambda: service)
    with pytest.raises(RuntimeError, match="bundle changed"):
        data_bundle.publish_to_blob(archive, expected_base_blob="original")
    client.upload_blob.assert_not_called()


def test_bundle_rejects_manifest_with_missing_asset(tmp_path):
    import io
    import tarfile
    from scripts.data_bundle import validate_archive

    archive = tmp_path / "bundle.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        for name, content in {
            "bundle.json": {"cities": ["mumbai"]},
            "surfaces/manifest.json": {"surfaces": {"aqi": {"geotiff_filename": "aqi/missing.tif"}}},
        }.items():
            raw = json.dumps(content).encode()
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            tar.addfile(info, io.BytesIO(raw))
    with pytest.raises(ValueError, match="Missing or empty assets for mumbai"):
        validate_archive(archive)


def test_reload_rejects_wrong_pointer_before_downloading(monkeypatch):
    from scripts import data_bundle

    service = Mock()
    container = service.get_container_client.return_value
    container.get_blob_client.return_value.download_blob.return_value.readall.return_value = json.dumps(
        {"blob": "bundles/current.tar.gz", "sha256": "a" * 64}
    ).encode()
    monkeypatch.setattr(data_bundle, "_blob_service", lambda: service)
    with pytest.raises(ValueError, match="differs"):
        data_bundle._fetch_from_blob(force=False, expected_sha256="old")
    assert container.get_blob_client.call_count == 1


def test_versioned_only_startup_cannot_fall_back(monkeypatch):
    from scripts import data_bundle

    monkeypatch.setenv("REQUIRE_VERSIONED_BUNDLE", "1")
    latest = Mock(side_effect=RuntimeError("Cannot read the current bundle pointer"))
    monkeypatch.setattr(data_bundle, "_fetch_from_blob", latest)
    fallback = Mock()
    monkeypatch.setattr(requests, "get", fallback)
    with pytest.raises(RuntimeError, match="pointer"):
        data_bundle.fetch(["https://example.test/canonical.tar.gz"])
    latest.assert_called_once_with(False, require_pointer=True)
    fallback.assert_not_called()


def test_committed_archive_retry_does_not_move_pointer(monkeypatch, tmp_path):
    import hashlib
    from types import SimpleNamespace
    from azure.core.exceptions import ResourceExistsError
    from scripts import data_bundle

    body = b"same archive"
    digest = hashlib.sha256(body).hexdigest()
    archive = tmp_path / "data.tar.gz"
    archive.write_bytes(body)
    monkeypatch.setattr(data_bundle, "validate_archive", lambda _: {})
    latest, version = Mock(), Mock()
    pointer = {"blob": f"bundles/geosense-data-{digest}.tar.gz", "sha256": digest}
    latest.download_blob.return_value.readall.return_value = json.dumps(pointer).encode()
    version.upload_blob.side_effect = ResourceExistsError("already exists")
    version.get_blob_properties.return_value = SimpleNamespace(size=len(body), metadata={"sha256": digest}, etag="version")
    version.download_blob.return_value.chunks.return_value = [body]
    service = Mock()
    clients = service.get_container_client.return_value.get_blob_client
    clients.side_effect = {data_bundle.LATEST_POINTER_BLOB: latest, pointer["blob"]: version}.__getitem__
    monkeypatch.setattr(data_bundle, "_blob_service", lambda: service)
    assert data_bundle.publish_to_blob(archive, expected_base_blob="older") == pointer
    latest.upload_blob.assert_not_called()
    version.download_blob.return_value.chunks.return_value = [b"corrupt data"]
    with pytest.raises(RuntimeError, match="Uploaded bundle checksum mismatch"):
        data_bundle.publish_to_blob(archive, expected_base_blob="older")
    latest.upload_blob.assert_not_called()


def test_guarded_upload_preserves_other_writer_pointer(monkeypatch, tmp_path):
    import hashlib
    from types import SimpleNamespace
    from azure.core import MatchConditions
    from azure.core.exceptions import ResourceModifiedError
    from scripts import data_bundle

    body = b"new archive"
    digest = hashlib.sha256(body).hexdigest()
    archive = tmp_path / "data.tar.gz"
    archive.write_bytes(body)
    monkeypatch.setattr(data_bundle, "validate_archive", lambda _: {})
    latest, version = Mock(), Mock()
    previous = {"blob": "reviewed-base", "sha256": "old"}
    latest.download_blob.return_value.readall.return_value = json.dumps(previous).encode()
    latest.download_blob.return_value.properties.etag = "reviewed-pointer-etag"
    latest.upload_blob.side_effect = ResourceModifiedError("pointer changed")
    version.get_blob_properties.return_value = SimpleNamespace(
        size=len(body), metadata={"sha256": digest}, etag="version-etag"
    )
    version.download_blob.return_value.chunks.return_value = [body[:4], body[4:]]
    service = Mock()
    clients = service.get_container_client.return_value.get_blob_client
    clients.side_effect = {
        data_bundle.LATEST_POINTER_BLOB: latest,
        f"bundles/geosense-data-{digest}.tar.gz": version,
    }.__getitem__
    monkeypatch.setattr(data_bundle, "_blob_service", lambda: service)

    with pytest.raises(ResourceModifiedError, match="pointer changed"):
        data_bundle.publish_to_blob(archive, expected_base_blob=previous["blob"])
    version.download_blob.assert_called_once_with(
        etag="version-etag", match_condition=MatchConditions.IfNotModified
    )
    assert latest.upload_blob.call_args.kwargs == {
        "overwrite": True,
        "etag": "reviewed-pointer-etag",
        "match_condition": MatchConditions.IfNotModified,
    }
    assert clients.call_count == 2
