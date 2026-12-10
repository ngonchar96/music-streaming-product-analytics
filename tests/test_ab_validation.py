import sys
import pandas as pd

from pathlib import Path

import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from stage4_02_analyze_ab_test import validate_ab_data


class TestABValidation(unittest.TestCase):
    def test_accepts_user_without_exposure(self):
        validate_ab_data(assignment, first_launch, exposure, playback)

    def test_first_launch_without_user_4(self):
        with self.assertRaisesRegex(ValueError, 'без исхода первого запуска'):
            validate_ab_data(assignment, first_launch_without_user_4, exposure, playback)


assignment = pd.DataFrame(
        {
            'user_id': [1, 2, 3, 4],
            'assigned_variant': ['A', 'A', 'B', 'B'],
            'assigned_at': [pd.to_datetime('2026-01-01 00:00:00', utc=True),
                            pd.to_datetime('2026-01-01 00:00:00', utc=True),
                            pd.to_datetime('2026-01-01 00:00:00', utc=True),
                            pd.to_datetime('2026-01-01 00:00:00', utc=True)]
        }
    )

first_launch = pd.DataFrame(
        {
            'user_id': assignment['user_id'],
            'load_status': ['ready', 'ready', 'ready', 'load_error'],
            'load_duration_seconds': [3.0, 3.0, 3.0, None],
            'error_count': [0, 0, 0, 1]
        }
    )

exposure = pd.DataFrame(
        {
            'user_id': [1, 2, 3],
            'shown_variant': ['A', 'A', 'B'],
            'exposed_at': [pd.to_datetime('2026-01-01 00:00:03', utc=True),
                           pd.to_datetime('2026-01-01 00:00:03', utc=True),
                           pd.to_datetime('2026-01-01 00:00:03', utc=True)]
        }
    )

playback = pd.DataFrame(
        {
            'user_id': [4],
            'played_at': [pd.to_datetime('2026-02-06 00:00:00', utc=True)]
        }
    )

first_launch_without_user_4 = first_launch.loc[first_launch['user_id'] != 4]