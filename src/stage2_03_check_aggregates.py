import argparse
import math
from pathlib import Path

import duckdb
import pandas as pd


ACTIVITY_MONTHLY_TABLE = 'agg_user_activity_monthly'
ACTIVITY_TABLE = 'agg_user_activity'
TRANSACTIONS_TABLE = 'agg_user_transactions'

EXPECTED_ACTIVITY_RECORDS_COUNT = 410_502_905
EXPECTED_VALID_DURATION_RECORDS_COUNT = 410_430_811
EXPECTED_EXCLUDED_DURATION_RECORDS_COUNT = 72_094
EXPECTED_TRANSACTION_RECORDS_COUNT = 22_978_755


def parse_args(
    argv: list[str] | None = None,
) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            'Read-only quality gates для aggregate layer '
            'аналитической базе DuckDB.'
        )
    )

    parser.add_argument(
        '--database-path',
        type=Path,
        required=True,
        help='Путь к аналитической базе DuckDB.',
    )

    return parser.parse_args(argv)


def resolve_path(path: Path) -> Path:
    resolved_path = path.resolve()

    if not resolved_path.is_file():
        raise FileNotFoundError(
            f'Не найден файл базы DuckDB: {resolved_path}'
        )

    return resolved_path


def validate_required_table(
    connection: duckdb.DuckDBPyConnection,
    table_name: str,
) -> None:
    table_exists = connection.execute(
        '''
        SELECT 1
        FROM information_schema.tables
        WHERE table_schema = 'main'
          AND table_name = ?
          AND table_type = 'BASE TABLE'
        LIMIT 1
        ''',
        [table_name],
    ).fetchone()

    if table_exists is None:
        raise RuntimeError(
            'В базе DuckDB отсутствует обязательная физическая '
            f'таблица: {table_name}'
        )


def add_nonzero_metric_violations(
    metrics: pd.Series,
    metric_descriptions: dict[str, str],
    violations: list[str],
) -> None:
    for metric, description in metric_descriptions.items():
        value = metrics[metric]

        if value != 0:
            violations.append(f'{description}: {value}')


def add_expected_metric_violation(
    metrics: pd.Series,
    metric: str,
    expected_value: int,
    description: str,
    violations: list[str],
) -> None:
    actual_value = metrics[metric]

    if pd.isna(actual_value) or actual_value != expected_value:
        violations.append(
            f'{description}: expected={expected_value}, '
            f'actual={actual_value}'
        )


def raise_gate_violations(
    gate_name: str,
    violations: list[str],
) -> None:
    if violations:
        raise RuntimeError(
            f'{gate_name} gate не пройден:\n'
            + '\n'.join(
                f'- {violation}'
                for violation in violations
            )
        )


def audit_activity_monthly(
    connection: duckdb.DuckDBPyConnection,
) -> pd.DataFrame:
    return connection.execute('''
        WITH base AS (
            SELECT
                *,
                ROW_NUMBER() OVER (
                    PARTITION BY msno, activity_month
                ) AS grain_row_number
            FROM agg_user_activity_monthly
        )

        SELECT
            COUNT(*) AS monthly_rows_count,
            COUNT(*) FILTER (
                WHERE grain_row_number > 1
            ) AS duplicate_grain_excess_count,
            COUNT(*) FILTER (
                WHERE msno IS NULL OR TRIM(msno) = ''
            ) AS invalid_msno_count,
            COUNT(*) FILTER (
                WHERE activity_month IS NULL
            ) AS null_activity_month_count,
            COUNT(*) FILTER (
                WHERE first_activity_date IS NULL
                   OR last_activity_date IS NULL
                   OR first_activity_date > last_activity_date
            ) AS invalid_date_range_count,
            COUNT(*) FILTER (
                WHERE (
                    first_activity_date IS NOT NULL
                    AND activity_month IS NOT NULL
                    AND CAST(
                        DATE_TRUNC('month', first_activity_date)
                        AS DATE
                    ) <> activity_month
                )
                OR (
                    last_activity_date IS NOT NULL
                    AND activity_month IS NOT NULL
                    AND CAST(
                        DATE_TRUNC('month', last_activity_date)
                        AS DATE
                    ) <> activity_month
                )
            ) AS outside_activity_month_count,
            COUNT(*) FILTER (
                WHERE active_days_count IS NULL
                   OR active_days_count <= 0
            ) AS nonpositive_active_days_count,
            COUNT(*) FILTER (
                WHERE valid_duration_records_count IS NULL
                   OR excluded_duration_records_count IS NULL
                   OR valid_duration_records_count
                        + excluded_duration_records_count
                        <> active_days_count
            ) AS duration_reconciliation_error_count,
            COUNT(*) FILTER (
                WHERE validated_listening_seconds IS NULL
                   OR validated_listening_seconds < 0
            ) AS invalid_validated_seconds_count,
            SUM(active_days_count) AS activity_records_total_count,
            SUM(
                valid_duration_records_count
            ) AS valid_duration_records_total_count,
            SUM(
                excluded_duration_records_count
            ) AS excluded_duration_records_total_count
        FROM base
    ''').fetchdf()


def validate_activity_monthly(
    activity_monthly_check: pd.DataFrame,
    expected_activity_records_count: int,
    expected_valid_duration_records_count: int,
    expected_excluded_duration_records_count: int,
) -> None:
    if activity_monthly_check.empty:
        raise RuntimeError(
            'audit_activity_monthly не вернула результат.'
        )

    metrics = activity_monthly_check.iloc[0]
    violations: list[str] = []

    if metrics['monthly_rows_count'] == 0:
        violations.append(
            f'Таблица {ACTIVITY_MONTHLY_TABLE} пуста.'
        )

    zero_required_metrics = {
        'duplicate_grain_excess_count': (
            'избыточные строки на grain (msno, activity_month)'
        ),
        'invalid_msno_count': 'некорректные msno',
        'null_activity_month_count': 'NULL в activity_month',
        'invalid_date_range_count': (
            'некорректные или отсутствующие границы дат'
        ),
        'outside_activity_month_count': (
            'границы дат вне activity_month'
        ),
        'nonpositive_active_days_count': (
            'неположительные или отсутствующие active_days_count'
        ),
        'duration_reconciliation_error_count': (
            'ошибки reconciliation duration-record counts'
        ),
        'invalid_validated_seconds_count': (
            'NULL или отрицательные validated_listening_seconds'
        ),
    }

    add_nonzero_metric_violations(
        metrics,
        zero_required_metrics,
        violations,
    )
    add_expected_metric_violation(
        metrics,
        'activity_records_total_count',
        expected_activity_records_count,
        'source-to-monthly activity records reconciliation',
        violations,
    )
    add_expected_metric_violation(
        metrics,
        'valid_duration_records_total_count',
        expected_valid_duration_records_count,
        'valid duration records reconciliation',
        violations,
    )
    add_expected_metric_violation(
        metrics,
        'excluded_duration_records_total_count',
        expected_excluded_duration_records_count,
        'excluded duration records reconciliation',
        violations,
    )

    raise_gate_violations(
        ACTIVITY_MONTHLY_TABLE,
        violations,
    )


def audit_activity(
    connection: duckdb.DuckDBPyConnection,
) -> pd.DataFrame:
    return connection.execute('''
        WITH base AS (
            SELECT
                *,
                ROW_NUMBER() OVER (
                    PARTITION BY msno
                ) AS grain_row_number
            FROM agg_user_activity
        )

        SELECT
            COUNT(*) AS activity_users_count,
            COUNT(*) FILTER (
                WHERE grain_row_number > 1
            ) AS duplicate_msno_excess_count,
            COUNT(*) FILTER (
                WHERE msno IS NULL OR TRIM(msno) = ''
            ) AS invalid_msno_count,
            COUNT(*) FILTER (
                WHERE active_months_count IS NULL
                   OR active_months_count <= 0
            ) AS nonpositive_active_months_count,
            COUNT(*) FILTER (
                WHERE active_days_count IS NULL
                   OR active_days_count <= 0
                   OR active_days_count < active_months_count
            ) AS invalid_active_days_count,
            COUNT(*) FILTER (
                WHERE first_activity_date IS NULL
                   OR last_activity_date IS NULL
                   OR first_activity_date > last_activity_date
            ) AS invalid_date_range_count,
            COUNT(*) FILTER (
                WHERE valid_duration_records_count IS NULL
                   OR excluded_duration_records_count IS NULL
                   OR valid_duration_records_count
                        + excluded_duration_records_count
                        <> active_days_count
            ) AS duration_reconciliation_error_count,
            COUNT(*) FILTER (
                WHERE validated_listening_seconds IS NULL
                   OR validated_listening_seconds < 0
            ) AS invalid_validated_seconds_count
        FROM base
    ''').fetchdf()


def audit_activity_reconciliation(
    connection: duckdb.DuckDBPyConnection,
) -> pd.DataFrame:
    return connection.execute('''
        SELECT
            'monthly' AS layer,
            COUNT(*) AS activity_months_total_count,
            SUM(active_days_count) AS active_days_total_count,
            SUM(num_25_count) AS num_25_total_count,
            SUM(num_50_count) AS num_50_total_count,
            SUM(num_75_count) AS num_75_total_count,
            SUM(num_985_count) AS num_985_total_count,
            SUM(num_100_count) AS num_100_total_count,
            SUM(
                daily_unique_tracks_sum
            ) AS daily_unique_tracks_total_sum,
            SUM(
                total_track_events_count
            ) AS total_track_events_total_count,
            SUM(
                validated_listening_seconds
            ) AS validated_listening_seconds_total,
            SUM(
                valid_duration_records_count
            ) AS valid_duration_records_total_count,
            SUM(
                excluded_duration_records_count
            ) AS excluded_duration_records_total_count
        FROM agg_user_activity_monthly

        UNION ALL

        SELECT
            'user' AS layer,
            SUM(active_months_count) AS activity_months_total_count,
            SUM(active_days_count) AS active_days_total_count,
            SUM(num_25_count) AS num_25_total_count,
            SUM(num_50_count) AS num_50_total_count,
            SUM(num_75_count) AS num_75_total_count,
            SUM(num_985_count) AS num_985_total_count,
            SUM(num_100_count) AS num_100_total_count,
            SUM(
                daily_unique_tracks_sum
            ) AS daily_unique_tracks_total_sum,
            SUM(
                total_track_events_count
            ) AS total_track_events_total_count,
            SUM(
                validated_listening_seconds
            ) AS validated_listening_seconds_total,
            SUM(
                valid_duration_records_count
            ) AS valid_duration_records_total_count,
            SUM(
                excluded_duration_records_count
            ) AS excluded_duration_records_total_count
        FROM agg_user_activity
        ORDER BY layer
    ''').fetchdf()


def validate_activity(
    activity_check: pd.DataFrame,
    activity_reconciliation: pd.DataFrame,
) -> None:
    if activity_check.empty:
        raise RuntimeError(
            'audit_activity не вернула результат.'
        )

    metrics = activity_check.iloc[0]
    violations: list[str] = []

    if metrics['activity_users_count'] == 0:
        violations.append(
            f'Таблица {ACTIVITY_TABLE} пуста.'
        )

    zero_required_metrics = {
        'duplicate_msno_excess_count': (
            'избыточные строки на grain msno'
        ),
        'invalid_msno_count': 'некорректные msno',
        'nonpositive_active_months_count': (
            'неположительные или отсутствующие active_months_count'
        ),
        'invalid_active_days_count': (
            'некорректные active_days_count'
        ),
        'invalid_date_range_count': (
            'некорректные или отсутствующие границы дат'
        ),
        'duration_reconciliation_error_count': (
            'ошибки reconciliation duration-record counts'
        ),
        'invalid_validated_seconds_count': (
            'NULL или отрицательные validated_listening_seconds'
        ),
    }

    add_nonzero_metric_violations(
        metrics,
        zero_required_metrics,
        violations,
    )

    expected_layers = {'monthly', 'user'}
    actual_layers = set(activity_reconciliation['layer'])

    if (
        len(activity_reconciliation) != 2
        or actual_layers != expected_layers
    ):
        violations.append(
            'activity reconciliation должна содержать '
            'ровно слои monthly и user.'
        )
    else:
        reconciliation = activity_reconciliation.set_index(
            'layer'
        )
        monthly = reconciliation.loc['monthly']
        user = reconciliation.loc['user']

        exact_metrics = [
            'activity_months_total_count',
            'active_days_total_count',
            'num_25_total_count',
            'num_50_total_count',
            'num_75_total_count',
            'num_985_total_count',
            'num_100_total_count',
            'daily_unique_tracks_total_sum',
            'total_track_events_total_count',
            'valid_duration_records_total_count',
            'excluded_duration_records_total_count',
        ]

        for metric in exact_metrics:
            if monthly[metric] != user[metric]:
                violations.append(
                    f'{metric}: monthly={monthly[metric]}, '
                    f'user={user[metric]}'
                )

        monthly_seconds = monthly[
            'validated_listening_seconds_total'
        ]
        user_seconds = user[
            'validated_listening_seconds_total'
        ]

        if (
            pd.isna(monthly_seconds)
            or pd.isna(user_seconds)
            or not math.isclose(
                float(monthly_seconds),
                float(user_seconds),
                rel_tol=1e-12,
                abs_tol=1e-6,
            )
        ):
            violations.append(
                'validated_listening_seconds_total: '
                f'monthly={monthly_seconds}, user={user_seconds}'
            )

    raise_gate_violations(
        ACTIVITY_TABLE,
        violations,
    )


def audit_transactions(
    connection: duckdb.DuckDBPyConnection,
) -> pd.DataFrame:
    return connection.execute('''
        WITH base AS (
            SELECT
                *,
                ROW_NUMBER() OVER (
                    PARTITION BY msno
                ) AS grain_row_number
            FROM agg_user_transactions
        )

        SELECT
            COUNT(*) AS transaction_users_count,
            COUNT(*) FILTER (
                WHERE grain_row_number > 1
            ) AS duplicate_msno_excess_count,
            COUNT(*) FILTER (
                WHERE msno IS NULL OR TRIM(msno) = ''
            ) AS invalid_msno_count,
            COUNT(*) FILTER (
                WHERE transaction_records_count IS NULL
                   OR transaction_records_count <= 0
            ) AS nonpositive_transaction_records_count,
            COUNT(*) FILTER (
                WHERE transaction_days_count IS NULL
                   OR transaction_days_count <= 0
                   OR transaction_days_count
                        > transaction_records_count
            ) AS invalid_transaction_days_count,
            COUNT(*) FILTER (
                WHERE total_recorded_payment_amount IS NULL
                   OR total_recorded_payment_amount < 0
            ) AS invalid_recorded_payment_amount_count,
            COUNT(*) FILTER (
                WHERE auto_renew_records_count IS NULL
                   OR auto_renew_records_count < 0
                   OR auto_renew_records_count
                        > transaction_records_count
            ) AS invalid_auto_renew_records_count,
            COUNT(*) FILTER (
                WHERE cancel_records_count IS NULL
                   OR cancel_records_count < 0
                   OR cancel_records_count
                        > transaction_records_count
            ) AS invalid_cancel_records_count,
            COUNT(*) FILTER (
                WHERE first_transaction_date IS NULL
                   OR last_transaction_date IS NULL
                   OR first_transaction_date
                        > last_transaction_date
            ) AS invalid_transaction_date_range_count,
            COUNT(*) FILTER (
                WHERE latest_membership_expire_date IS NULL
            ) AS null_latest_membership_expire_date_count,
            SUM(
                transaction_records_count
            ) AS transaction_records_total_count
        FROM base
    ''').fetchdf()


def validate_transactions(
    transactions_check: pd.DataFrame,
    expected_transaction_records_count: int,
) -> None:
    if transactions_check.empty:
        raise RuntimeError(
            'audit_transactions не вернула результат.'
        )

    metrics = transactions_check.iloc[0]
    violations: list[str] = []

    if metrics['transaction_users_count'] == 0:
        violations.append(
            f'Таблица {TRANSACTIONS_TABLE} пуста.'
        )

    zero_required_metrics = {
        'duplicate_msno_excess_count': (
            'избыточные строки на grain msno'
        ),
        'invalid_msno_count': 'некорректные msno',
        'nonpositive_transaction_records_count': (
            'неположительные transaction_records_count'
        ),
        'invalid_transaction_days_count': (
            'некорректные transaction_days_count'
        ),
        'invalid_recorded_payment_amount_count': (
            'NULL или отрицательные recorded payment amounts'
        ),
        'invalid_auto_renew_records_count': (
            'некорректные auto_renew_records_count'
        ),
        'invalid_cancel_records_count': (
            'некорректные cancel_records_count'
        ),
        'invalid_transaction_date_range_count': (
            'некорректные или отсутствующие transaction dates'
        ),
        'null_latest_membership_expire_date_count': (
            'NULL в latest_membership_expire_date'
        ),
    }

    add_nonzero_metric_violations(
        metrics,
        zero_required_metrics,
        violations,
    )
    add_expected_metric_violation(
        metrics,
        'transaction_records_total_count',
        expected_transaction_records_count,
        'source-to-aggregate transaction records reconciliation',
        violations,
    )

    raise_gate_violations(
        TRANSACTIONS_TABLE,
        violations,
    )


def main(
    argv: list[str] | None = None,
) -> None:
    args = parse_args(argv)
    database_path = resolve_path(args.database_path)

    connection = duckdb.connect(
        str(database_path),
        read_only=True,
    )

    try:
        for table_name in (
            ACTIVITY_MONTHLY_TABLE,
            ACTIVITY_TABLE,
            TRANSACTIONS_TABLE,
        ):
            validate_required_table(
                connection,
                table_name,
            )

        activity_monthly_check = audit_activity_monthly(
            connection
        )

        print('== agg_user_activity_monthly ==')
        print(activity_monthly_check.to_string(index=False))

        validate_activity_monthly(
            activity_monthly_check,
            EXPECTED_ACTIVITY_RECORDS_COUNT,
            EXPECTED_VALID_DURATION_RECORDS_COUNT,
            EXPECTED_EXCLUDED_DURATION_RECORDS_COUNT,
        )

        print('agg_user_activity_monthly gate: OK')
        print()

        activity_check = audit_activity(connection)
        activity_reconciliation = (
            audit_activity_reconciliation(connection)
        )

        print('== agg_user_activity ==')
        print(activity_check.to_string(index=False))
        print()
        print('== activity monthly-to-user reconciliation ==')
        print(activity_reconciliation.to_string(index=False))

        validate_activity(
            activity_check,
            activity_reconciliation,
        )

        print('agg_user_activity gate: OK')
        print()

        transactions_check = audit_transactions(connection)

        print('== agg_user_transactions ==')
        print(transactions_check.to_string(index=False))

        validate_transactions(
            transactions_check,
            EXPECTED_TRANSACTION_RECORDS_COUNT,
        )

        print('agg_user_transactions gate: OK')
    finally:
        connection.close()


if __name__ == '__main__':
    main()
