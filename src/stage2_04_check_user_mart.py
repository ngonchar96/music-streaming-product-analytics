from pathlib import Path

import duckdb
import pandas as pd

from config import ANALYTICS_DB_PATH


MART_USERS_TABLE = 'mart_users'
MEMBERS_TABLE = 'stg_members'
ACTIVITY_MONTHLY_TABLE = 'agg_user_activity_monthly'
TRANSACTIONS_TABLE = 'agg_user_transactions'


def resolve_path(
        path: Path
) -> Path:
    resolved_path = path.resolve()

    if not resolved_path.is_file():
        raise FileNotFoundError(
            f'Не найден файл базы DuckDB: {resolved_path}'
        )

    return resolved_path


def validate_required_relation(
        connection: duckdb.DuckDBPyConnection,
        relation_name: str,
        expected_relation_type: str
) -> None:
    table_type = connection.execute('''
        SELECT table_type
        FROM information_schema.tables
        WHERE table_schema = 'main' AND table_name = ?
        LIMIT 1
    ''', [relation_name]
    ).fetchone()

    if table_type is not None:
        if table_type[0] != expected_relation_type:
            raise RuntimeError(
                f'{relation_name} имеет тип {table_type[0]}, '
                f'ожидался {expected_relation_type}.'
        )
    else:
        raise RuntimeError(
            f'В базе DuckDB отсутствует обязательный объект: '
            f'{relation_name}'
        )


def audit_mart_users(
        connection: duckdb.DuckDBPyConnection
) -> pd.DataFrame:
    return connection.execute('''
        WITH expected_first_activity AS (
            SELECT
                msno,
                MIN(activity_month)
                    AS expected_first_observed_activity_month,
                MAX(MAX(last_activity_date)) OVER () - MIN(first_activity_date) >= 59
                    AS expected_has_full_window
            FROM agg_user_activity_monthly
            GROUP BY msno
        ),
        expected_users AS (
            SELECT
                msno,
                m.msno IS NOT NULL AS expected_has_member_record,
                ea.msno IS NOT NULL AS expected_has_activity_records,
                t.msno IS NOT NULL AS expected_has_transaction_records,
                ea.expected_first_observed_activity_month,
                ea.expected_has_full_window        
            FROM stg_members m
            FULL OUTER JOIN expected_first_activity ea USING (msno)
            FULL OUTER JOIN agg_user_transactions t USING (msno)
        )
        SELECT
            COUNT(*) FILTER (WHERE mu.in_mart) AS mart_users_rows_count,
            COUNT(*) FILTER (
                WHERE mu.in_mart AND (mu.msno IS NULL OR TRIM(mu.msno) = '')
            ) AS invalid_msno,
            COUNT(mu.msno) - COUNT(DISTINCT mu.msno) AS duplicate_msno_excess_count,
            COUNT(*) FILTER (WHERE mu.in_mart IS NULL) AS missing_msno_count,
            COUNT(*) FILTER (
                WHERE mu.in_mart AND e.msno IS NULL
            ) AS unexpected_msno_count,
            COUNT(*) FILTER (
                WHERE mu.msno = e.msno
                    AND mu.has_member_record IS DISTINCT FROM e.expected_has_member_record
            ) AS member_flag_mismatch_count,
            COUNT(*) FILTER (
                WHERE mu.msno = e.msno
                    AND mu.has_activity_records IS DISTINCT FROM e.expected_has_activity_records
            ) AS activity_flag_mismatch_count,
            COUNT(*) FILTER (
                WHERE mu.msno = e.msno
                    AND mu.has_transaction_records IS DISTINCT FROM e.expected_has_transaction_records
            ) AS transaction_flag_mismatch_count,
            COUNT(*) FILTER (
                WHERE mu.msno = e.msno AND (
                    mu.first_observed_activity_month IS DISTINCT FROM e.expected_first_observed_activity_month
                )
            ) AS first_activity_fields_mismatch_count,
            COUNT(*) FILTER (
                WHERE mu.msno = e.msno AND
                    (e.expected_has_full_window IS TRUE AND (first_30d_active_days_count IS NULL
                                                                OR first_30d_active_days_count < 1 
                                                                OR first_30d_active_days_count > 30
                                                                OR returned_d30_59 IS NULL)
                    OR e.expected_has_full_window IS NOT TRUE AND (first_30d_active_days_count IS NOT NULL
                                                                    OR returned_d30_59 IS NOT NULL))
            ) AS invalid_activity_window_count
        FROM (SELECT *, TRUE AS in_mart FROM mart_users) mu
        FULL OUTER JOIN expected_users e USING (msno)
    ''').fetchdf()


def validate_mart_users(
        mart_users_check: pd.DataFrame
) -> None:
    if mart_users_check.empty:
        raise RuntimeError(
            'audit_mart_users не вернула результат.'
        )

    metrics = mart_users_check.iloc[0]
    violations: list[str] = []

    zero_required_metrics = {
        'invalid_msno': (
            'пустые или NULL msno'
        ),
        'duplicate_msno_excess_count': (
            'строки сверх одной на msno'
        ),
        'missing_msno_count': (
            'пользователи из источников отсутствуют в mart_users'
        ),
        'unexpected_msno_count': (
            'пользователи в mart_users отсутствуют во всех источниках'
        ),
        'member_flag_mismatch_count': (
            'расхождения has_member_record с stg_members'
        ),
        'activity_flag_mismatch_count': (
            'расхождения has_activity_records с agg_user_activity_monthly'
        ),
        'transaction_flag_mismatch_count': (
            'расхождения has_transaction_records с agg_user_transactions'
        ),
        'first_activity_fields_mismatch_count': (
            'расхождения первого месяца с monthly aggregate'
        ),
        'invalid_activity_window_count': (
            'несоответствие флага expected_has_full_window и соответствующих показателей активности'
        )
    }

    if metrics['mart_users_rows_count'] == 0:
        violations.append('В mart_users 0 строк.')

    for metric, description in zero_required_metrics.items():
        if metrics[metric] != 0:
            violations.append(
                description
            )

    if violations:
        raise RuntimeError(
            f'{MART_USERS_TABLE} gate не пройден:\n'
            + '\n'.join(
                f'- {violation}'
                for violation in violations
            )
        )


def main() -> None:
    database_path = resolve_path(ANALYTICS_DB_PATH)

    connection = duckdb.connect(str(database_path), read_only=True)

    required_relations = {
        MEMBERS_TABLE: 'VIEW',
        MART_USERS_TABLE: 'BASE TABLE',
        ACTIVITY_MONTHLY_TABLE: 'BASE TABLE',
        TRANSACTIONS_TABLE: 'BASE TABLE'
    }

    try:
        for relation_name, expected_relation_type in required_relations.items():
            validate_required_relation(
                connection,
                relation_name,
                expected_relation_type
            )

        mart_users_check = audit_mart_users(connection)

        print('== mart_users ==')
        print(mart_users_check.to_string(index=False))

        validate_mart_users(mart_users_check)

        print('mart_users gate: OK')

    finally:
        connection.close()


if __name__ == '__main__':
    main()
