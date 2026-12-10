import pandas as pd

from scipy.stats import binomtest
from stage4_01_generate_ab_data import generate_ab_data

from statsmodels.stats.proportion import proportions_ztest

from math import hypot

from scipy.stats import sem


def validate_ab_data(
    assignment: pd.DataFrame,
    first_launch: pd.DataFrame,
    exposure: pd.DataFrame,
    playback: pd.DataFrame,
) -> None:
    required_columns = (
        ('assignment', assignment, {'user_id', 'assigned_variant', 'assigned_at'}),
        ('first_launch', first_launch, {'user_id', 'load_status', 'load_duration_seconds', 'error_count'}),
        ('exposure', exposure, {'user_id', 'shown_variant', 'exposed_at'}),
        ('playback', playback, {'user_id', 'played_at'}),
    )
    for table_name, table, columns in required_columns:
        if not table.columns.is_unique:
            raise ValueError(f'{table_name}: имена столбцов должны быть уникальны')
        missing_columns = columns.difference(table.columns)
        if missing_columns:
            raise ValueError(f'{table_name}: отсутствуют столбцы {", ".join(sorted(missing_columns))}')

    assignment_ids = assignment['user_id']
    if assignment_ids.isna().any():
        raise ValueError('assignment: есть пропуски в user_id')
    if not assignment_ids.is_unique:
        raise ValueError('assignment: есть повторы user_id')

    assigned_variant = assignment['assigned_variant']
    if not assigned_variant.isin(['A', 'B']).all():
        raise ValueError('assignment: в assigned_variant допустимы только A и B без пропусков')
    group_sizes = assigned_variant.value_counts()
    for variant in ('A', 'B'):
        if group_sizes.get(variant, 0) < 2:
            raise ValueError(f'assignment: в группе {variant} меньше двух пользователей')

    timestamp_columns = (
        ('assignment', 'assigned_at', assignment['assigned_at']),
        ('exposure', 'exposed_at', exposure['exposed_at']),
        ('playback', 'played_at', playback['played_at']),
    )
    for table_name, column, timestamps in timestamp_columns:
        if not pd.api.types.is_datetime64_any_dtype(timestamps.dtype) or timestamps.isna().any():
            raise ValueError(f'{table_name}: {column} должен содержать даты pandas без пропусков')
        if (timestamps.dt.tz is None) != (assignment['assigned_at'].dt.tz is None):
            raise ValueError(f'{table_name}: {column} и assigned_at должны быть сопоставимы по часовому поясу')

    for table_name, table in (
        ('first_launch', first_launch), ('exposure', exposure), ('playback', playback),
    ):
        if not table['user_id'].isin(assignment_ids).all():
            raise ValueError(f'{table_name}: есть user_id без соответствующего назначения')

    if not first_launch['user_id'].is_unique:
        raise ValueError('first_launch: есть повторы user_id')
    if len(first_launch) != len(assignment):
        raise ValueError('first_launch: есть назначенные пользователи без исхода первого запуска')

    load_status = first_launch['load_status']
    if not load_status.isin(['ready', 'load_error']).all():
        raise ValueError('first_launch: в load_status допустимы только ready и load_error без пропусков')

    error_count = first_launch['error_count']
    if (
        not pd.api.types.is_any_real_numeric_dtype(error_count.dtype)
        or error_count.isna().any()
        or not error_count.between(0, float('inf'), inclusive='left').all()
        or not error_count.mod(1).eq(0).all()
    ):
        raise ValueError('first_launch: error_count должен быть заполненным неотрицательным целым числом')
    if not error_count[load_status.eq('load_error')].gt(0).all():
        raise ValueError('first_launch: для load_error поле error_count должно быть больше нуля')

    duration = first_launch['load_duration_seconds']
    if duration[load_status.eq('ready')].isna().any():
        raise ValueError('first_launch: для ready нужно заполнить load_duration_seconds')
    if (
        not pd.api.types.is_any_real_numeric_dtype(duration.dtype)
        or not duration.dropna().between(0, float('inf'), inclusive='left').all()
    ):
        raise ValueError('first_launch: заполненная длительность должна быть конечным неотрицательным числом')

    exposure_with_assignment = exposure[['user_id', 'shown_variant', 'exposed_at']].merge(
        assignment[['user_id', 'assigned_variant', 'assigned_at']],
        on='user_id',
        how='left',
        validate='many_to_one',
    )
    matches_variant = exposure_with_assignment['shown_variant'].eq(exposure_with_assignment['assigned_variant'])
    if not matches_variant.fillna(False).all():
        raise ValueError('exposure: показанный вариант не совпадает с назначенным')
    if not exposure_with_assignment['exposed_at'].ge(exposure_with_assignment['assigned_at']).all():
        raise ValueError('exposure: есть показы раньше назначения')


def main() -> None:
    assignment, first_launch, exposure, playback = generate_ab_data()
    validate_ab_data(assignment, first_launch, exposure, playback)

    playback_with_assignment = playback.merge(
        assignment[['user_id', 'assigned_at']],
        on="user_id",
        how="left",
        validate="many_to_one",
    )

    elapsed = (
            playback_with_assignment['played_at'] - playback_with_assignment['assigned_at']
    )

    valid_returning_window = (elapsed >= pd.Timedelta(days=30)) & (elapsed < pd.Timedelta(days=60))
    returning_user_ids = playback_with_assignment.loc[valid_returning_window, 'user_id']

    analysis_users = assignment[["user_id", "assigned_variant"]].copy()

    analysis_users['returned_30_60'] = (
        analysis_users['user_id'].isin(returning_user_ids).astype(int)
    )

    issue_mask = (
            first_launch['error_count'].gt(0)
            | first_launch['load_duration_seconds'].gt(10)
    )

    issue_user_ids = first_launch.loc[issue_mask, 'user_id']

    analysis_users['first_launch_issue'] = (
        analysis_users['user_id'].isin(issue_user_ids).astype(int)
    )

    SRM_ALPHA = 0.05

    n_assigned = len(assignment)
    n_a = int(assignment["assigned_variant"].eq("A").sum())

    srm_result = binomtest(
        k=n_a,
        n=n_assigned,
        p=0.5,
        alternative="two-sided",
    )

    print(f"SRM p-value: {srm_result.pvalue:.4f}")
    print("SRM обнаружен" if srm_result.pvalue < SRM_ALPHA else "SRM не обнаружен")
    print()

    analysis_users_summary = analysis_users.groupby('assigned_variant', as_index=False).agg(
        n_users=('user_id', 'size'),
        n_returned=('returned_30_60', 'sum'),
        n_issues=('first_launch_issue', 'sum'),
    )

    analysis_users_summary['retention'] = analysis_users_summary['n_returned'] / analysis_users_summary['n_users']
    analysis_users_summary['issue_rate'] = analysis_users_summary['n_issues'] / analysis_users_summary['n_users']

    print(analysis_users_summary)
    print()

    summary = analysis_users_summary.set_index('assigned_variant').loc[['B', 'A']]

    z_retention, p_value_retention = proportions_ztest(
        count=summary['n_returned'].to_numpy(),
        nobs=summary['n_users'].to_numpy(),
        value=0,
        alternative="two-sided",
        prop_var=False
    )

    print(z_retention, p_value_retention)
    print()

    returned_a = analysis_users.loc[analysis_users['assigned_variant'].eq('A'), 'returned_30_60'].to_numpy()
    returned_b = analysis_users.loc[analysis_users['assigned_variant'].eq('B'), 'returned_30_60'].to_numpy()

    se_a = sem(returned_a, ddof=0)
    se_b = sem(returned_b, ddof=0)

    se_diff = hypot(se_a, se_b)
    retention_diff = summary.loc['B', 'retention'] - summary.loc['A', 'retention']

    print(f'Разница retention B - A: {round(retention_diff * 100, 2)} п.п.\n'
          f'Двусторонний 95% доверительный интервал: от {round((retention_diff - 1.96 * se_diff) * 100, 2)} '
          f'до {round((retention_diff + 1.96 * se_diff) * 100, 2)} п.п.')
    print()

    issues_a = analysis_users.loc[analysis_users['assigned_variant'].eq('A'), 'first_launch_issue'].to_numpy()
    issue_b = analysis_users.loc[analysis_users['assigned_variant'].eq('B'), 'first_launch_issue'].to_numpy()

    se_issue_a = sem(issues_a, ddof=0)
    se_issue_b = sem(issue_b, ddof=0)

    se_diff_issue = hypot(se_issue_a, se_issue_b)
    issue_diff = summary.loc['B', 'issue_rate'] - summary.loc['A', 'issue_rate']
    upper_95_border_issue = issue_diff + 1.645 * se_diff_issue

    print(f'Наблюдаемая разница issue_rate B-A: {round(issue_diff * 100, 2)} п.п.')
    print(
        f'Guardrail пройден. Верхняя 95% граница разницы issue_rate B-A {round(upper_95_border_issue * 100, 4)} меньше 0.5 п.п.'
        if upper_95_border_issue < 0.005
        else f'Guardrail не пройден. Верхняя 95% граница разницы issue_rate B-A {round(upper_95_border_issue * 100, 4)} не ниже 0.5 п.п.')


if __name__ == '__main__':
    main()