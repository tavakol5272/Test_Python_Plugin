import unittest
import os
from tests.config.definitions import ROOT_DIR
from app.app import App
from sdk.moveapps_io import MoveAppsIo
import pandas as pd
import movingpandas as mpd

OUTPUT_DIR = os.path.join(ROOT_DIR, 'tests/resources/output')
REPORT_PATH = os.path.join(OUTPUT_DIR, 'tracking_quality_report.csv')


class MyTestCase(unittest.TestCase):

    def setUp(self) -> None:
        os.environ['APP_ARTIFACTS_DIR'] = OUTPUT_DIR
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        self.remove_report()
        self.addCleanup(self.remove_report)
        self.sut = App(moveapps_io=MoveAppsIo())
        self.config = {"expected_interval_minutes": 60, "max_speed_kmh": 100}

    @staticmethod
    def remove_report():
        if os.path.exists(REPORT_PATH):
            os.remove(REPORT_PATH)

    @staticmethod
    def create_input() -> mpd.TrajectoryCollection:
        # ID_1: hourly and slow
        # ID_2: one location missing (2 h gap), followed by a jump of 20 degrees (> 1000 km/h)
        df = pd.DataFrame([
            {'timestamp_utc': "2024-01-01 00:00:00", 'coords_x': 0.0, 'coords_y': 0, 'my_track': 'ID_1'},
            {'timestamp_utc': "2024-01-01 01:00:00", 'coords_x': 0.1, 'coords_y': 0, 'my_track': 'ID_1'},
            {'timestamp_utc': "2024-01-01 02:00:00", 'coords_x': 0.2, 'coords_y': 0, 'my_track': 'ID_1'},
            {'timestamp_utc': "2024-01-01 00:00:00", 'coords_x': 0.0, 'coords_y': 0, 'my_track': 'ID_2'},
            {'timestamp_utc': "2024-01-01 01:00:00", 'coords_x': 0.1, 'coords_y': 0, 'my_track': 'ID_2'},
            {'timestamp_utc': "2024-01-01 02:00:00", 'coords_x': 0.2, 'coords_y': 0, 'my_track': 'ID_2'},
            {'timestamp_utc': "2024-01-01 04:00:00", 'coords_x': 20.2, 'coords_y': 0, 'my_track': 'ID_2'}
        ])
        return mpd.TrajectoryCollection(
            df,
            traj_id_col='my_track',
            t='timestamp_utc',
            crs='epsg:4326',
            x='coords_x', y='coords_y'
        )

    def assert_expected_report(self):
        report = pd.read_csv(REPORT_PATH).set_index("track_id")
        self.assertEqual(["ID_1", "ID_2"], report.index.tolist())

        good = report.loc["ID_1"]
        self.assertEqual(100, good["quality_score"])
        self.assertEqual("Excellent", good["quality_class"])

        flawed = report.loc["ID_2"]
        self.assertEqual(4, flawed["total_observations"])
        self.assertAlmostEqual(80, flawed["completeness_score"])  # 4 of 5 expected locations
        self.assertAlmostEqual(66.67, flawed["regularity_score"])  # 2 of 3 intervals as expected
        self.assertAlmostEqual(66.67, flawed["speed_score"])  # 2 of 3 speeds plausible
        self.assertAlmostEqual(120, flawed["maximum_gap_minutes"])
        self.assertAlmostEqual(72.22, flawed["quality_score"])  # (0.25*80 + 0.35*66.67) / 0.6
        self.assertEqual("Moderate", flawed["quality_class"])

    def test_sample_data_is_returned_unchanged(self):
        # prepare
        data: mpd.TrajectoryCollection = pd.read_pickle(
            os.path.join(ROOT_DIR, 'tests/resources/app/input4_LatLon.pickle.gz'))
        before = data.to_point_gdf().copy()

        # execute
        actual = self.sut.execute(data=data, config=self.config)

        # verify
        self.assertIs(data, actual)
        pd.testing.assert_frame_equal(before, actual.to_point_gdf())
        self.assertEqual(len(data.trajectories), len(pd.read_csv(REPORT_PATH)))

    def test_scores(self):
        self.sut.execute(data=self.create_input(), config=self.config)
        self.assert_expected_report()

    def test_scores_with_projected_data(self):
        # prepare
        lonlat = self.create_input()
        projected = mpd.TrajectoryCollection(
            lonlat.to_point_gdf().to_crs("ESRI:54009"),
            traj_id_col=lonlat.get_traj_id_col()
        )

        # execute
        actual = self.sut.execute(data=projected, config=self.config)

        # verify
        self.assert_expected_report()
        self.assertEqual("ESRI:54009", actual.get_crs().to_string())

    def test_track_with_too_few_valid_locations(self):
        # prepare: the second location is outside the range of valid coordinates
        df = pd.DataFrame([
            {'timestamp_utc': "2024-01-01 00:00:00", 'coords_x': 1, 'coords_y': 1, 'my_track': 'ID_1'},
            {'timestamp_utc': "2024-01-01 01:00:00", 'coords_x': 200, 'coords_y': 95, 'my_track': 'ID_1'}
        ])
        data = mpd.TrajectoryCollection(
            df, traj_id_col='my_track', t='timestamp_utc', crs='epsg:4326', x='coords_x', y='coords_y')

        # execute
        self.sut.execute(data=data, config=self.config)

        # verify
        row = pd.read_csv(REPORT_PATH).iloc[0]
        self.assertEqual(1, row["valid_observations"])
        self.assertEqual("Insufficient data", row["quality_class"])
        self.assertTrue(pd.isna(row["quality_score"]))

    def test_invalid_settings(self):
        for setting_id in self.config:
            for value in [0, -5, None]:
                with self.subTest(setting_id=setting_id, value=value):
                    with self.assertRaisesRegex(ValueError, setting_id):
                        self.sut.execute(data=self.create_input(), config={**self.config, setting_id: value})

    def test_empty_input(self):
        self.assertIsNone(self.sut.execute(data=mpd.TrajectoryCollection([]), config=self.config))
        self.assertFalse(os.path.exists(REPORT_PATH))