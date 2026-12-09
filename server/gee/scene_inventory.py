"""Provenance for the filtered source scenes, before per-pixel masking."""
from datetime import datetime, timezone

import ee


def source_scenes(collection):
    rows = collection.reduceColumns(
        ee.Reducer.toList(2), ["system:index", "system:time_start"]
    ).get("list").getInfo()
    return [
        {"scene_index": index, "acquired_at": datetime.fromtimestamp(
            milliseconds / 1000, tz=timezone.utc
        ).isoformat()}
        for index, milliseconds in sorted(rows)
    ]
