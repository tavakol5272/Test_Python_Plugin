from sdk.moveapps_spec import hook_impl
from sdk.moveapps_io import MoveAppsIo
from movingpandas import TrajectoryCollection
import logging
import numpy as np
import pandas as pd

EARTH_RADIUS_KM = 6371.0
REPORT_FILE = "tracking_quality_report.csv"

# Relative importance of the three checks; divided by their sum when the score is computed
WEIGHT_COMPLETENESS = 0.25
WEIGHT_REGULARITY = 0.15
WEIGHT_SPEED = 0.20

REPORT_COLUMNS = [
    "track_id",
    "total_observations",
    "valid_observations",
    "completeness_score",
    "regularity_score",
    "speed_score",
    "maximum_gap_minutes",
    "maximum_speed_kmh",
    "quality_score",
    "quality_class"
]


def haversine(lat1, lon1, lat2, lon2):
    """Calculate geographical distance in kilometres."""
    lat1, lon1, lat2, lon2 = map(np.radians, [lat1, lon1, lat2, lon2])
    a = (
        np.sin((lat2 - lat1) / 2) ** 2
        + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def classify_quality(score):
    if score >= 90:
        return "Excellent"
    elif score >= 75:
        return "Good"
    elif score >= 60:
        return "Moderate"
    else:
        return "Poor"


def get_positive_number(config, setting_id):
    """Read a numeric setting and stop with a clear message if it cannot be used."""
    value = config[setting_id]
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not np.isfinite(value)
        or value <= 0
    ):
        raise ValueError(f"Setting '{setting_id}' must be a number greater than 0, but is: {value}")
    return float(value)


def assess_track(track_id, track, expected_interval_minutes, max_speed_kmh):
    """Assess one track. `track` has the timestamps as index and the columns `lat` and `lon`."""
    track = track.sort_index()
    valid = (
        track["lat"].between(-90, 90)
        & track["lon"].between(-180, 180)
        & ~track.index.duplicated()
    )
    clean = track[valid]

    row = {
        "track_id": track_id,
        "total_observations": len(track),
        "valid_observations": len(clean)
    }

    # At least two valid locations are required
    if len(clean) < 2:
        row["quality_class"] = "Insufficient data"
        return row

    intervals = clean.index.to_series().diff().dt.total_seconds() / 60

    # 1. Sampling completeness
    expected_observations = round(intervals.sum() / expected_interval_minutes) + 1
    completeness_score = min(100, len(clean) / expected_observations * 100)

    # 2. Sampling regularity
    relative_error = (intervals.dropna() - expected_interval_minutes).abs() / expected_interval_minutes
    regularity_score = 100 * (1 - relative_error).clip(0, 1).mean()

    # 3. Movement speed plausibility
    distances = haversine(
        clean["lat"].shift(1), clean["lon"].shift(1),
        clean["lat"], clean["lon"]
    )
    speeds = (distances / (intervals / 60)).dropna()
    speed_score = (speeds <= max_speed_kmh).mean() * 100

    # Weighted overall quality score
    quality_score = (
        WEIGHT_COMPLETENESS * completeness_score
        + WEIGHT_REGULARITY * regularity_score
        + WEIGHT_SPEED * speed_score
    ) / (WEIGHT_COMPLETENESS + WEIGHT_REGULARITY + WEIGHT_SPEED)

    row.update({
        "completeness_score": round(completeness_score, 2),
        "regularity_score": round(regularity_score, 2),
        "speed_score": round(speed_score, 2),
        "maximum_gap_minutes": round(intervals.max(), 2),
        "maximum_speed_kmh": round(speeds.max(), 2),
        "quality_score": round(quality_score, 2),
        "quality_class": classify_quality(quality_score)
    })
    return row


def assess_tracking_quality(data, expected_interval_minutes, max_speed_kmh):
    """Create the quality report with one row per track."""
    locations = data.to_point_gdf()

    # Distances need lon/lat; this is a copy, the App's output keeps its projection
    lonlat = locations.geometry.to_crs("EPSG:4326")
    coordinates = pd.DataFrame(
        {"lat": lonlat.y.to_numpy(), "lon": lonlat.x.to_numpy()},
        index=locations.index
    )
    track_ids = locations[data.get_traj_id_col()].to_numpy()

    rows = [
        assess_track(track_id, track, expected_interval_minutes, max_speed_kmh)
        for track_id, track in coordinates.groupby(track_ids)
    ]
    return pd.DataFrame(rows, columns=REPORT_COLUMNS)


class App(object):

    def __init__(self, moveapps_io):
        self.moveapps_io = moveapps_io

    @hook_impl
    def execute(self, data: TrajectoryCollection, config: dict) -> TrajectoryCollection:

        expected_interval_minutes = get_positive_number(config, "expected_interval_minutes")
        max_speed_kmh = get_positive_number(config, "max_speed_kmh")

        if data is None or len(data.trajectories) == 0:
            logging.warning("The input contains no tracks. No quality report is created.")
            return None

        logging.info(
            f"Assessing {len(data.trajectories)} track(s) with an expected interval of "
            f"{expected_interval_minutes} minutes and a maximum speed of {max_speed_kmh} km/h"
        )
        report = assess_tracking_quality(data, expected_interval_minutes, max_speed_kmh)

        report_path = self.moveapps_io.create_artifacts_file(REPORT_FILE)
        report.to_csv(report_path, index=False)
        logging.info(f"Saved the quality report to {report_path}")
        logging.info(report.to_string(index=False))

        # The tracking data is passed on unchanged to the next App
        return data