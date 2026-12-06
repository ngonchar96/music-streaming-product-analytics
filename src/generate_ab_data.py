import numpy as np
import pandas as pd


N_USERS = 20_000
SEED = 42


def generate_ab_data():
    user_ids = range(1, N_USERS + 1)

    rng = np.random.default_rng(SEED)

    assigned_variants = rng.choice(
        ['A', 'B'],
        size=N_USERS,
        replace=True,
        p=[0.5, 0.5],
    )

    assigned_times = pd.date_range(
        start='2026-01-01 00:00:00',
        periods=N_USERS,
        freq='min',
        tz='UTC',
    )

    assignment = pd.DataFrame(
        {
            'user_id': user_ids,
            'assigned_variant': assigned_variants,
            'assigned_at': assigned_times,
        }
    )

    launch_scenarios = pd.Series(
        rng.choice(
            ['normal', 'slow', 'error'],
            size=len(assignment),
            replace=True,
            p=[0.98, 0.01, 0.01],
        ),
        index=assignment.index,
    )

    first_launch = pd.DataFrame(
        {
            'user_id': assignment['user_id'],
            'load_status': launch_scenarios.map(
                {'normal': 'ready', 'slow': 'ready', 'error': 'load_error'}
            ),
            'load_duration_seconds': launch_scenarios.map(
                {'normal': 3.0, 'slow': 12.0, 'error': np.nan}
            ),
            'error_count': launch_scenarios.map(
                {'normal': 0, 'slow': 0, 'error': 1}
            ),
        }
    )

    ready_launches = first_launch.loc[
        first_launch['load_status'].eq('ready'),
        ['user_id', 'load_duration_seconds'],
    ]

    ready_launches = ready_launches.merge(
        assignment,
        on='user_id',
        validate='one_to_one',
    )

    exposure = pd.DataFrame(
        {
            'user_id': ready_launches['user_id'],
            'shown_variant': ready_launches['assigned_variant'],
            'exposed_at': ready_launches['assigned_at'] + pd.to_timedelta(
                ready_launches['load_duration_seconds'], unit='s'
            ),
        }
    )

    return_probabilities = assignment['assigned_variant'].map({'A': 0.30, 'B': 0.32})
    return_draws = rng.random(len(assignment))
    returned_mask = return_draws < return_probabilities

    returning_users = assignment.loc[
        returned_mask, ['user_id', 'assigned_at']
    ]

    days_until_playback = rng.integers(30, 60, size=len(returning_users))

    playback = pd.DataFrame(
        {
            'user_id': returning_users['user_id'],
            'played_at': returning_users['assigned_at']
                         + pd.to_timedelta(days_until_playback, unit='D'),
        }
    )

    return assignment, first_launch, exposure, playback
