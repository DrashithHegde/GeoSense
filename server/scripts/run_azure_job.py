"""GeoSense ingestion entrypoint for GitHub Actions and isolated local runs."""
from __future__ import annotations

import argparse
import atexit
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SERVER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_ROOT))

_RASTERIO_PROJ_DATA = Path(sys.prefix) / "Lib" / "site-packages" / "rasterio" / "proj_data"
if _RASTERIO_PROJ_DATA.is_dir():
    os.environ["PROJ_LIB"] = str(_RASTERIO_PROJ_DATA)
    os.environ["PROJ_DATA"] = str(_RASTERIO_PROJ_DATA)

from app.core.cities import CITIES, get_city, use_city  # noqa: E402
from app.services.ingestion_log import finish_run, start_run  # noqa: E402


def _bootstrap_gee_credentials() -> None:
    """Write GEE_SERVICE_ACCOUNT_JSON (if set) to a private temp file for GOOGLE_APPLICATION_CREDENTIALS."""
    sa_json = os.getenv("GEE_SERVICE_ACCOUNT_JSON", "").strip()
    if sa_json and not os.getenv("GOOGLE_APPLICATION_CREDENTIALS"):
        fd, name = tempfile.mkstemp(prefix="geosense-gee-", suffix=".json")
        target = Path(name)
        atexit.register(target.unlink, missing_ok=True)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(sa_json)
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(target)


def _manifest_record(city: str, layer: str) -> dict[str, Any]:
    path = get_city(city).data_dir / "surfaces" / "manifest.json"
    if not path.exists():
        return {}
    try:
        return (json.loads(path.read_text(encoding="utf-8")).get("surfaces") or {}).get(layer) or {}
    except Exception:
        return {}


def _parse_iso(val: str | None) -> datetime | None:
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _check_new_satellite_imagery(city: str, task: str, end_date: str | None = None) -> tuple[bool, datetime | None, str]:
    """Return (has_new_imagery, latest_scene_ts, reason) without inventing observations."""
    _bootstrap_gee_credentials()

    import ee
    from app.services.municipality_boundaries import get_study_region_bounds
    from gee.gee_client import initialize_ee

    initialize_ee()
    with use_city(city):
        bounds = get_study_region_bounds()
        region = ee.Geometry.Rectangle(list(bounds), proj="EPSG:4326", geodesic=False)
        now = datetime.fromisoformat(end_date).replace(tzinfo=timezone.utc) if end_date else datetime.now(timezone.utc)
        end = now.strftime("%Y-%m-%d")
        if task in ("ndvi", "water", "indices"):
            col_id = "COPERNICUS/S2_SR_HARMONIZED"
            window_days = 14
            manifest_key = {"water": "water_health", "indices": "ndmi"}.get(task, task)
            col = ee.ImageCollection(col_id).filterBounds(region)
        else:
            from app.services.surfaces.lst_surface import get_lst_export_aoi
            region = get_lst_export_aoi()
            window_days = 45
            manifest_key = "lst"
            l8 = ee.ImageCollection("LANDSAT/LC08/C02/T1_L2").filterBounds(region)
            l9 = ee.ImageCollection("LANDSAT/LC09/C02/T1_L2").filterBounds(region)
            col = l8.merge(l9)
        col = col.filterDate((now - timedelta(days=window_days)).strftime("%Y-%m-%d"), end)

        size = int(col.size().getInfo())
        if size == 0:
            return False, None, f"0 scenes in last {window_days}d"
        latest_ms = col.aggregate_max("system:time_start").getInfo()
        if not latest_ms:
            return False, None, "no system:time_start metadata"
        latest_dt = datetime.fromtimestamp(float(latest_ms) / 1000.0, tz=timezone.utc)

        prev_rec = _manifest_record(city, manifest_key)
        previous_end = _parse_iso((prev_rec.get("source_period") or {}).get("end"))
        if previous_end and latest_dt < previous_end:
            return False, latest_dt, f"latest scene {latest_dt.isoformat()} before existing window end {previous_end.isoformat()}"
        prev_ts = None if previous_end else _parse_iso(prev_rec.get("source_timestamp"))
        if prev_ts and latest_dt <= prev_ts:
            return False, latest_dt, f"latest scene {latest_dt.isoformat()} <= existing {prev_ts.isoformat()}"
        return True, latest_dt, f"new scene {latest_dt.isoformat()} ({size} scenes in {window_days}d)"


def _run_cmd(command: list[str], timeout_s: int = 1800, *, private_output: bool = False) -> int:
    print("$ " + " ".join(command), flush=True)
    # Exporter exceptions can include signed Earth Engine download URLs.
    output = subprocess.DEVNULL if private_output else None
    proc = subprocess.run(command, cwd=SERVER_ROOT, timeout=timeout_s, stdout=output, stderr=output)
    return proc.returncode


def _run_fast_ml(city: str) -> dict[str, Any]:
    """Run cell ML pipeline with psycopg2 execute_values batching."""
    from psycopg2.extras import execute_values
    from app.database import get_db
    from app.services.ml import cell_features as cf
    from app.services.ml import cell_models as cm
    from app.services.ml import pipeline as ml_pipeline

    orig_feat = ml_pipeline.persist_cell_features
    orig_res = ml_pipeline.persist_results

    def fast_feats(db, rows, sources, observed_at):
        meta = json.dumps({"cell_features": {"version": cf.FEATURE_VERSION, "sources": sources, "computed_at": datetime.now(timezone.utc).isoformat()}})
        env_rows = [
            (
                r["cell_id"], observed_at, r.get("ndvi_mean"), r.get("lst_mean"), r.get("wh_mean"),
                None if r.get("water_px") is None else r["water_px"] * 100.0,
                None if r.get("aqi_idw") is None else int(round(r["aqi_idw"])),
                "openaq_cpcb_idw" if r.get("aqi_idw") is not None else None, meta,
            )
            for r in rows
        ]
        raw = db.connection().connection
        with raw.cursor() as cur:
            execute_values(
                cur,
                """
                INSERT INTO environment_data (cell_id, observed_at, ndvi, lst, water_health_score, water_extent_m2,
                                              aqi, aqi_source_type, source_metadata)
                VALUES %s
                ON CONFLICT (cell_id, observed_at) DO UPDATE SET
                    ndvi = EXCLUDED.ndvi, lst = EXCLUDED.lst, water_health_score = EXCLUDED.water_health_score,
                    water_extent_m2 = EXCLUDED.water_extent_m2, aqi = EXCLUDED.aqi,
                    aqi_source_type = EXCLUDED.aqi_source_type,
                    source_metadata = environment_data.source_metadata || EXCLUDED.source_metadata
                """,
                env_rows,
                template="(%s, %s, %s, %s, %s, %s, %s, %s, CAST(%s AS jsonb))",
                page_size=1000,
            )
            cur.execute("SELECT cell_id, id FROM environment_data WHERE observed_at = %s", (observed_at,))
            env_map = {cid: eid for cid, eid in cur.fetchall()}
            feat_rows = [
                (
                    r["cell_id"], observed_at,
                    json.dumps({"schema_version": "2.0", "feature_version": cf.FEATURE_VERSION, "raw_values": r,
                                "sources": sources, "snapshot_at": observed_at.isoformat()}),
                    env_map[r["cell_id"]],
                )
                for r in rows
            ]
            execute_values(
                cur,
                """
                INSERT INTO engineered_features (cell_id, observed_at, feature_values, environment_data_id)
                VALUES %s
                ON CONFLICT (cell_id, observed_at) DO UPDATE SET
                    feature_values = EXCLUDED.feature_values, environment_data_id = EXCLUDED.environment_data_id
                """,
                feat_rows,
                template="(%s, %s, CAST(%s AS jsonb), %s)",
                page_size=1000,
            )
        return len(env_rows)

    def fast_res(db, observed_at, iso, xgbr, wh, layers=None):
        now = datetime.now(timezone.utc)
        payload = []
        for layer, lr in (layers or {}).items():
            for cid, r in lr.get("results", {}).items():
                top = ", ".join(f"{d['label']} {d['direction']} norm ({d['z']:+.1f}σ)" for d in r["dominant_deviations"][:2])
                word = {"high": "unusually high", "low": "unusually low", "pattern": "unusual pattern"}[r["direction"]]
                payload.append((cid, observed_at, now, r["score"], r["is_anomaly"], lr["model"],
                                f"{layer}_{r['direction']}_outlier" if r["is_anomaly"] else f"{layer}_inlier",
                                f"{lr['name']}: {word} ({top})." if r["is_anomaly"] else None,
                                json.dumps({"model": lr["model"], "features": lr["features"], **r}, default=float)))
        for cid, r in iso.get("results", {}).items():
            top = ", ".join(f"{d['label']} {d['direction']} city norm ({d['z']:+.1f}σ)" for d in r["dominant_deviations"][:2])
            payload.append((cid, observed_at, now, r["score"], r["is_anomaly"], cm.IF_MODEL,
                            "isolation_forest_spatial_anomaly" if r["is_anomaly"] else "isolation_forest_spatial_inlier",
                            f"Multivariate outlier: {top}." if r["is_anomaly"] else None,
                            json.dumps({"model": cm.IF_MODEL, "features": iso["features"], **r}, default=float)))
        for cid, r in xgbr.get("results", {}).items():
            payload.append((cid, observed_at, now, r["residual_c"], r["flag"] != "explained", cm.XGB_MODEL, r["flag"],
                            (f"Observed LST {r['observed_lst_c']}°C vs {r['expected_lst_c']}°C expected from land cover "
                             f"(residual {r['residual_c']:+.1f}°C).") if r["flag"] != "explained" else None,
                            json.dumps({"model": cm.XGB_MODEL, "cv_metrics": xgbr["metrics"], **r}, default=float)))
        for cid, r in wh.get("results", {}).items():
            payload.append((cid, observed_at, now, r["robust_z"], r["flag"] == "low_water_condition", cm.WH_MODEL, r["flag"],
                            (f"Water Health index {r['wh_mean']:.3f} is {abs(r['robust_z']):.1f} robust-σ below the "
                             f"median of water cells.") if r["flag"] == "low_water_condition" else None,
                            json.dumps({"model": cm.WH_MODEL, "median": wh["median"], "mad_scaled": wh["mad_scaled"], **r}, default=float)))
        names = [cm.IF_MODEL, cm.XGB_MODEL, cm.WH_MODEL] + [c["model"] for c in cm.LAYER_IF.values()]
        raw = db.connection().connection
        with raw.cursor() as cur:
            cur.execute("DELETE FROM anomaly_results WHERE observed_at = %s AND model_name = ANY(%s) "
                        "AND cell_id IN (SELECT id FROM spatial_cells WHERE city = %s)", (observed_at, names, city))
            if payload:
                cur.execute("SELECT cell_id, id FROM environment_data WHERE observed_at = %s", (observed_at,))
                env_map = {cid: eid for cid, eid in cur.fetchall()}
                cur.execute("SELECT cell_id, id FROM engineered_features WHERE observed_at = %s", (observed_at,))
                feat_map = {cid: fid for cid, fid in cur.fetchall()}
                rows_db = [(*row, feat_map.get(row[0]), env_map.get(row[0])) for row in payload]
                execute_values(
                    cur,
                    """
                    INSERT INTO anomaly_results (cell_id, observed_at, detected_at, anomaly_score, is_anomaly, model_name,
                                                 anomaly_type, root_cause, evidence, engineered_feature_id, environment_data_id)
                    VALUES %s
                    ON CONFLICT (cell_id, observed_at, model_name) DO UPDATE SET
                        detected_at = EXCLUDED.detected_at, anomaly_score = EXCLUDED.anomaly_score,
                        is_anomaly = EXCLUDED.is_anomaly, anomaly_type = EXCLUDED.anomaly_type,
                        root_cause = EXCLUDED.root_cause, evidence = EXCLUDED.evidence
                    """,
                    rows_db,
                    template="(%s, %s, %s, %s, %s, %s, %s, %s, CAST(%s AS jsonb), %s, %s)",
                    page_size=1000,
                )
        return len(payload)

    ml_pipeline.persist_cell_features = fast_feats
    ml_pipeline.persist_results = fast_res
    try:
        with use_city(city), get_db() as db:
            return ml_pipeline.run_cell_ml_pipeline(db)
    finally:
        ml_pipeline.persist_cell_features = orig_feat
        ml_pipeline.persist_results = orig_res


def _trigger_backend_reload(expected_sha256: str | None = None) -> None:
    import requests
    url = os.getenv("BACKEND_RELOAD_URL", "").strip()
    token = os.getenv("ADMIN_TOKEN", "").strip()
    if not url:
        return
    headers = {"X-Admin-Token": token} if token else {}
    for attempt in range(1, 4):
        try:
            params = {"expected_sha256": expected_sha256} if expected_sha256 else None
            r = requests.post(url, headers=headers, params=params, timeout=(10, 180))
            r.raise_for_status()
            reply = r.json()
            if reply.get("status") != "reloaded":
                raise RuntimeError("Backend did not confirm bundle reload")
            if expected_sha256 and (reply.get("bundle") or {}).get("sha256") != expected_sha256:
                raise RuntimeError("Backend did not load the published bundle checksum")
            print("Backend confirmed bundle reload", flush=True)
            return
        except (requests.RequestException, ValueError, RuntimeError) as exc:
            print(f"Backend reload attempt {attempt} failed ({type(exc).__name__})", flush=True)
            if isinstance(exc, requests.HTTPError) and exc.response is not None and exc.response.status_code in (400, 401, 403, 404):
                break
            if attempt < 3:
                time.sleep(3 * attempt)
    raise RuntimeError("Backend reload failed")


def _require_fresh_aqi(record: dict[str, Any]) -> None:
    from app.services.surfaces.aqi_station_surface import MIN_STATIONS, aqi_expired

    if (record.get("generation_status") != "generated" or aqi_expired(record)
            or len(record.get("stations") or []) < MIN_STATIONS
            or not (record.get("coverage") or {}).get("supported_pixels")):
        raise RuntimeError("AQI generation did not produce a fresh publishable surface")


def _verify_published_aqi(city: str, record: dict[str, Any]) -> None:
    import requests

    origin = os.environ["BACKEND_RELOAD_URL"].split("/api/", 1)[0]
    reply = requests.get(f"{origin}/api/surfaces/aqi/latest", params={"city": city},
                         headers={"Cache-Control": "no-cache"}, timeout=30)
    if not reply.ok:
        raise RuntimeError(f"Public AQI verification returned HTTP {reply.status_code}")
    live = reply.json()
    if (live.get("city") != city or not live.get("available")
            or live.get("source_timestamp") != record.get("source_timestamp")
            or live.get("generated_at") != record.get("generated_at")):
        raise RuntimeError("Public AQI endpoint did not serve the generated city surface")


def _verify_publication_log(run_id: int, blob: str, checksum: str) -> None:
    from sqlalchemy import text
    from app.database import engine

    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT status, bundle_blob, metadata->>'sha256' FROM ingestion_runs WHERE id = :id"),
            {"id": run_id},
        ).one_or_none()
    if row != ("succeeded", blob, checksum):
        raise RuntimeError("Could not verify the publication audit record")


def _require_composite_aqi(aqi: dict[str, Any], composite: dict[str, Any]) -> None:
    source_timestamp = aqi.get("source_timestamp")
    if (not source_timestamp or composite.get("generation_status") != "generated"
            or "air" not in (composite.get("inputs_used") or [])
            or composite.get("air_source_timestamp") != source_timestamp):
        raise RuntimeError("Composite does not use the freshly generated AQI")


def _verify_aqi_artifacts(record: dict[str, Any], surfaces: Path) -> None:
    checksums = record.get("checksums") or {}
    for kind in ("geotiff", "sharp_png", "glow_png", "halo_png"):
        filename = record.get(f"{kind}_filename")
        if not filename or not checksums.get(f"{kind}_sha256"):
            raise RuntimeError(f"Missing AQI artifact or checksum: {kind}")
        artifact = (surfaces / filename).resolve()
        if not artifact.is_relative_to(surfaces.resolve()) or not artifact.is_file():
            raise RuntimeError(f"Invalid AQI artifact path: {kind}")
        with artifact.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != checksums[f"{kind}_sha256"]:
                raise RuntimeError(f"AQI artifact checksum mismatch: {kind}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run GeoSense data ingestion")
    parser.add_argument("--job-name", default=os.getenv("CONTAINER_APP_JOB_NAME", "manual-job"))
    parser.add_argument("--city", choices=["mumbai", "delhi", "bengaluru"], default="mumbai")
    parser.add_argument(
        "--only",
        choices=["migrate", "cells", "aqi", "composite", "ndvi", "lst", "water", "indices", "render", "ml", "prune", "bundle", "reload"],
        action="append",
    )
    parser.add_argument("--publish", action="store_true", help="Pack, validate, upload to Blob, and reload backend if data updated")
    parser.add_argument("--prepare", action="store_true", help="Generate in an isolated data directory without production audit writes")
    parser.add_argument("--expected-base-sha256", help="Require this baseline checksum before generation")
    parser.add_argument("--force", action="store_true", help="Skip new-imagery check and force extraction")
    parser.add_argument("--end-date", help="Exclusive UTC satellite window end for an isolated run")
    args = parser.parse_args()

    _bootstrap_gee_credentials()
    import scripts.data_bundle as db_mod

    only = args.only or ["aqi", "composite"]
    if args.end_date:
        try:
            end = datetime.strptime(args.end_date, "%Y-%m-%d").date()
        except ValueError:
            parser.error("--end-date must be YYYY-MM-DD")
        if (not args.prepare or end.isoformat() != args.end_date or end > datetime.now(timezone.utc).date()
                or not set(only).intersection({"ndvi", "water", "lst", "indices"})):
            parser.error("--end-date requires an isolated satellite task and a non-future UTC date")
    if args.prepare and (args.publish or not os.getenv("GEOSENSE_DATA_DIR") or
                         set(only) - {"aqi", "ndvi", "water", "indices", "lst", "render", "composite"}):
        parser.error("--prepare requires an isolated GEOSENSE_DATA_DIR and surface generation tasks only")
    if args.publish and {"bundle", "reload", "migrate", "cells", "prune"}.intersection(only):
        parser.error("Use the publication workflow only for layer generation and ML")
    if args.publish and not all(
        os.getenv(name, "").strip() for name in ("AZURE_STORAGE_ACCOUNT_URL", "BACKEND_RELOAD_URL", "ADMIN_TOKEN")
    ):
        parser.error("Publication requires private Blob access and authenticated reload configuration")
    composite_inputs = {"aqi", "ndvi", "water", "lst"}
    if args.publish and composite_inputs.intersection(only):
        if "composite" not in only or any(only.index("composite") < only.index(task)
                                         for task in composite_inputs.intersection(only)):
            parser.error("Rebuild Composite after all requested source inputs")
    if args.publish and os.getenv("PUBLISH_SINGLE_CITY"):
        parser.error("Publication uses the shared all-city bundle")

    # Ensure job starts from the latest durable bundle in Blob Storage
    urls = [u.strip() for u in os.getenv("DATA_BUNDLE_URL", "").split(",") if u.strip()]
    baseline = {}
    base_blob = None
    if args.publish:
        if not db_mod._fetch_from_blob(force=True, require_pointer=True):
            raise RuntimeError("Could not download the existing private production bundle")
        baseline = json.loads(db_mod.MARKER.read_text(encoding="utf-8"))
        base_blob = baseline.get("blob")
        if not base_blob or base_blob == db_mod.CANONICAL_BLOB or not baseline.get("sha256"):
            raise RuntimeError("Publication requires an existing checksummed versioned bundle")
        if args.expected_base_sha256 and baseline["sha256"] != args.expected_base_sha256:
            raise RuntimeError("Production bundle differs from the approved baseline")
    elif args.prepare and os.getenv("AZURE_STORAGE_ACCOUNT_URL"):
        if not db_mod._fetch_from_blob(force=True, require_pointer=True):
            raise RuntimeError("Could not verify the private baseline for preparation")
    elif not args.prepare and (os.getenv("AZURE_STORAGE_ACCOUNT_URL") or urls):
        db_mod.fetch(urls, force=True)

    updated_any = False
    failed_sources = set()

    for task in only:
        if failed_sources and task in {"render", "composite"}:
            print(f"[{task}] skipped because source tasks failed: {sorted(failed_sources)}", flush=True)
            continue
        if "ndvi" in failed_sources and task == "indices":
            print("[indices] skipped because its NDVI source window is unavailable", flush=True)
            continue
        run_id = None if args.prepare else start_run(args.job_name, args.city, task,
                           metadata={"input_bundle": base_blob, "input_sha256": baseline.get("sha256")})
        if args.publish and run_id is None:
            print("Could not start the ingestion_runs record. Publication cancelled.", file=sys.stderr)
            return 1
        try:
            if task == "migrate":
                rc = _run_cmd([sys.executable, "scripts/db_init.py"], timeout_s=300)
                if rc != 0:
                    raise RuntimeError(f"db_init exited {rc}")
                finish_run(run_id, status="succeeded")
                continue

            if task == "bundle":
                rc = _run_cmd([sys.executable, "scripts/upload_data_bundle.py"], timeout_s=600)
                if rc != 0:
                    raise RuntimeError(f"upload_data_bundle exited {rc}")
                finish_run(run_id, status="succeeded")
                continue

            if task == "reload":
                _trigger_backend_reload()
                finish_run(run_id, status="succeeded")
                continue

            if task in ("ndvi", "water", "lst", "indices") and not args.force:
                has_new, latest_dt, reason = _check_new_satellite_imagery(args.city, task, args.end_date)
                print(f"[{task}] imagery check: {reason}", flush=True)
                if not has_new and (latest_dt is None or not args.end_date):
                    if latest_dt is None:
                        raise RuntimeError(f"No usable {task} imagery for {args.city}")
                    finish_run(run_id, status="skipped_no_new_data", source_timestamp=latest_dt, metadata={"reason": reason})
                    continue

            if task == "render" and any(x in only for x in ("ndvi", "water", "lst", "indices")) and not updated_any:
                finish_run(run_id, status="skipped_no_new_data")
                continue

            if task == "ml":
                summary = _run_fast_ml(args.city)
                snap_ts = _parse_iso(summary.get("snapshot_at"))
                finish_run(
                    run_id,
                    status="succeeded",
                    source_timestamp=snap_ts,
                    records_processed=int(summary.get("anomaly_rows_written") or 0),
                    metadata={"cells": summary.get("cells")},
                )
                updated_any = True
                continue

            script_map = {
                "cells": "scripts/generate_spatial_cells.py",
                "aqi": "scripts/generate_aqi_station_surface.py",
                "composite": "scripts/generate_composite_surface.py",
                "ndvi": "scripts/generate_ndvi_surface.py",
                "water": "scripts/generate_water_health_surface.py",
                "lst": "scripts/generate_lst_surface.py",
                "indices": "scripts/generate_index_surfaces.py",
                "render": "scripts/render_heatmaps.py",
                "prune": "scripts/prune_surfaces.py",
            }
            cmd = [sys.executable, script_map[task], "--city", args.city]
            if args.end_date and task in ("ndvi", "water", "lst", "indices"):
                cmd.extend(["--end-date" if task == "water" else "--end", args.end_date])
                if task == "indices":
                    cmd.extend(["--start", (end - timedelta(days=14)).isoformat()])
            if task == "render":
                cmd += ["--only", "ndvi", "--only", "water_health", "--only", "lst"]
            started = time.monotonic()
            rc = _run_cmd(cmd, timeout_s=1800, private_output=args.prepare)
            if rc != 0:
                raise RuntimeError(f"{script_map[task]} exited {rc}")

            if task == "cells":
                finish_run(run_id, status="succeeded")
                continue

            mkey = {"water": "water_health", "indices": "ndmi"}.get(task, task)
            rec = _manifest_record(args.city, mkey)
            if task == "aqi":
                _require_fresh_aqi(rec)
                _verify_aqi_artifacts(rec, get_city(args.city).data_dir / "surfaces")
            if task == "composite" and "aqi" in only:
                _require_composite_aqi(_manifest_record(args.city, "aqi"), rec)
            if task in ("ndvi", "lst", "water", "indices", "composite") and not (rec.get("geotiff_filename") or (rec.get("files") or {}).get("geotiff")):
                raise RuntimeError(f"{task} did not produce a GeoTIFF manifest entry")
            src_ts = _parse_iso(rec.get("source_timestamp") or rec.get("generated_at"))
            recs = len(rec.get("stations") or []) if task == "aqi" else rec.get("valid_pixels")
            if args.prepare:
                print(json.dumps({"city": args.city, "task": task, "status": "prepared",
                                  "duration_s": round(time.monotonic() - started, 1),
                                  "run_id": os.getenv("GITHUB_RUN_ID"), "attempt": os.getenv("GITHUB_RUN_ATTEMPT"),
                                  "source_timestamp": rec.get("source_timestamp") or (rec.get("source_period") or {}).get("end"),
                                  "records_processed": recs, "coverage": rec.get("coverage"),
                                  "image_count": rec.get("image_count")}), flush=True)
            finish_run(
                run_id,
                status="succeeded",
                source_timestamp=src_ts,
                records_processed=int(recs) if isinstance(recs, (int, float)) else None,
                metadata={"generation_status": rec.get("generation_status")},
            )
            if task != "prune":
                updated_any = True
        except Exception as exc:
            finish_run(run_id, status="failed", error_message=type(exc).__name__)
            print(f"[{task}] FAILED ({type(exc).__name__})", file=sys.stderr, flush=True)
            if args.prepare and task in {"aqi", "ndvi", "water", "lst", "indices"}:
                failed_sources.add(task)
                continue
            return 1

    if failed_sources:
        return 1
    if args.publish and updated_any:
        pub_run_id = start_run(args.job_name, args.city, "publish",
                               metadata={"input_bundle": base_blob, "input_sha256": baseline.get("sha256")})
        if pub_run_id is None:
            print("Could not start the publication audit record.", file=sys.stderr)
            return 1
        try:
            cities = [args.city] if os.getenv("PUBLISH_SINGLE_CITY") else None
            if not cities:
                cities = [c for c in CITIES if (CITIES[c].data_dir / "surfaces" / "manifest.json").exists()]
            if set(cities) != set(CITIES):
                raise RuntimeError("Refusing to publish a bundle missing one or more cities")
            with tempfile.TemporaryDirectory(prefix="geosense-publish-") as tmp:
                archive = Path(tmp) / "geosense-data.tar.gz"
                if "aqi" in only:
                    aqi = _manifest_record(args.city, "aqi")
                    _require_fresh_aqi(aqi)
                    _require_composite_aqi(aqi, _manifest_record(args.city, "composite"))
                    _verify_aqi_artifacts(aqi, get_city(args.city).data_dir / "surfaces")
                db_mod.pack(archive, cities)
                if "aqi" in only:
                    _require_fresh_aqi(aqi)
                pointer = db_mod.publish_to_blob(archive, expected_base_blob=base_blob,
                                                 expected_base_sha256=baseline["sha256"])
            finish_run(pub_run_id, status="running", bundle_blob=pointer["blob"],
                       metadata={"sha256": pointer["sha256"], "phase": "pointer_published"})
            _trigger_backend_reload(pointer["sha256"])
            if "aqi" in only:
                _verify_published_aqi(args.city, _manifest_record(args.city, "aqi"))
            finish_run(
                pub_run_id,
                status="succeeded",
                bundle_blob=pointer.get("blob"),
                metadata={"sha256": pointer.get("sha256"), "size_bytes": pointer.get("size_bytes")},
            )
            _verify_publication_log(pub_run_id, pointer["blob"], pointer["sha256"])
        except Exception as exc:
            message = str(exc) if type(exc) is RuntimeError else type(exc).__name__
            finish_run(pub_run_id, status="failed", error_message=message)
            print(f"[publish] FAILED: {message}", file=sys.stderr, flush=True)
            return 3 if "aqi" in only else 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
