import argparse
from pathlib import Path

import duckdb

import pandas as pd


MEMBERS_VIEW = 'stg_members'
TRANSACTIONS_VIEW = 'stg_transactions'
USER_LOGS_VIEW = 'stg_user_logs'


def parse_args(
    argv: list[str] | None = None,
) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            'Проверки качества источников в базе DuckDB в режиме чтения'
        )
    )

    parser.add_argument(
        '--database-path',
        type=Path,
        required=True,
        help=(
            'Путь к аналитической базе DuckDB.'
        )
    )

    parser.add_argument(
        '--include-user-logs',
        action='store_true',
        help=(
            'Включить тяжёлую проверку stg_user_logs. '
            'Флаг требует отдельного разрешения на полный scan.'
        ),
    )

    return parser.parse_args(argv)


def resolve_path(path: Path) -> Path:
    resolved_path = path.resolve()

    if not resolved_path.is_file():
        raise FileNotFoundError(
            f'Не найден файл базы DuckDB: {resolved_path}'
        )

    return resolved_path


def validate_required_view(
        connection: duckdb.DuckDBPyConnection,
        view_name: str
) -> None:
    view_exists = connection.execute('''
        SELECT 1
        FROM information_schema.views
        WHERE table_schema = 'main' AND table_name = ?
        LIMIT 1
    ''', [view_name]
    ).fetchone()

    if view_exists is None:
        raise RuntimeError(
            f'В базе DuckDB отсутствует обязательное представление: {view_name}'
)


def audit_members(
        connection: duckdb.DuckDBPyConnection
) -> pd.DataFrame:
    members_check = connection.execute('''
        SELECT
            COUNT(*) AS member_records_count,
            COUNT(*) FILTER (WHERE msno IS NULL OR TRIM(msno) = '') AS invalid_msno_count,
            COUNT(DISTINCT msno) FILTER (WHERE TRIM(msno) <> '') AS unique_valid_msno_count,
            COUNT(*) FILTER (WHERE TRIM(msno) <> '') - COUNT(DISTINCT msno) FILTER (WHERE TRIM(msno) <> '') AS duplicate_msno_excess_count,
            COUNT(*) FILTER (WHERE registration_init_date_raw IS NULL OR TRIM(registration_init_date_raw) = '') AS missing_registration_date_raw_count,
            COUNT(*) FILTER (WHERE TRIM(registration_init_date_raw) <> '' AND registration_init_date IS NULL) AS invalid_registration_date_count
        FROM stg_members
    ''').fetchdf()

    return members_check


def audit_transactions(
        connection: duckdb.DuckDBPyConnection
) -> pd.DataFrame:
    transactions_check = connection.execute('''
        WITH transaction_patterns AS (
            SELECT
                source_file,
                msno, 
                payment_method_id, 
                payment_plan_days, 
                plan_list_price, 
                actual_amount_paid, 
                is_auto_renew, 
                transaction_date_raw,
                transaction_date,
                membership_expire_date_raw,
                membership_expire_date, 
                is_cancel,
                COUNT(*) AS occurrences
            FROM stg_transactions
            GROUP BY 
                source_file,
                msno, 
                payment_method_id, 
                payment_plan_days, 
                plan_list_price, 
                actual_amount_paid, 
                is_auto_renew, 
                transaction_date_raw,
                transaction_date,
                membership_expire_date_raw,
                membership_expire_date, 
                is_cancel
        )
        
        SELECT
            source_file,
            SUM(occurrences) AS transaction_records_count,
            COALESCE(SUM(occurrences) FILTER (WHERE msno IS NULL OR TRIM(msno) = ''), 0) AS invalid_msno_count,
            COALESCE(SUM(occurrences) FILTER (WHERE transaction_date_raw IS NULL OR TRIM(transaction_date_raw) = ''), 0) AS missing_transaction_date_raw_count,
            COALESCE(SUM(occurrences) FILTER (WHERE TRIM(transaction_date_raw) <> '' AND transaction_date IS NULL), 0) AS invalid_transaction_date_count,
            COALESCE(SUM(occurrences) FILTER (WHERE membership_expire_date_raw IS NULL OR TRIM(membership_expire_date_raw) = ''), 0) AS missing_membership_expire_date_raw_count,
            COALESCE(SUM(occurrences) FILTER (WHERE TRIM(membership_expire_date_raw) <> '' AND membership_expire_date IS NULL), 0) AS invalid_membership_expire_date_count,
            COALESCE(SUM(occurrences) FILTER (WHERE is_auto_renew IS NULL OR is_auto_renew NOT IN (0, 1)), 0) AS invalid_auto_renew_count,
            COALESCE(SUM(occurrences) FILTER (WHERE is_cancel IS NULL OR is_cancel NOT IN (0, 1)), 0) AS invalid_cancel_count,
            COALESCE(SUM(occurrences) FILTER (WHERE actual_amount_paid IS NULL), 0) AS null_actual_amount_paid_count,
            COALESCE(SUM(occurrences) FILTER (WHERE actual_amount_paid < 0), 0) AS negative_actual_amount_paid_count,
            COUNT(occurrences) FILTER (WHERE occurrences > 1) AS exact_duplicate_groups_count,
            SUM(occurrences - 1) AS exact_duplicate_excess_count
        FROM transaction_patterns
        GROUP BY source_file
        ORDER BY source_file
    ''').fetchdf()

    return transactions_check


def audit_user_logs(
        connection: duckdb.DuckDBPyConnection
) -> pd.DataFrame:
    user_logs_check = connection.execute('''
        WITH base AS (
        SELECT
            source_file,
            msno,
            activity_date_raw,
            activity_date,
            num_25,
            num_50,
            num_75,
            num_985,
            num_100,
            num_unq,
            total_secs,
            total_secs / NULLIF((num_25 + num_50 + num_75 + num_985 + num_100), 0) AS ratio,
            COUNT(*) OVER (PARTITION BY source_file, msno, activity_date_raw) AS grain_group_size,
            ROW_NUMBER() OVER (PARTITION BY source_file, msno, activity_date_raw) AS grain_row_number
        FROM stg_user_logs
        )
        
        SELECT
            source_file,
            COUNT(*) AS log_records_count,
            COUNT(*) FILTER (WHERE msno IS NULL OR TRIM(msno) = '') AS invalid_msno_count,
            COUNT(*) FILTER (WHERE activity_date_raw IS NULL OR TRIM(activity_date_raw) = '') AS missing_activity_date_raw_count,
            COUNT(*) FILTER (WHERE activity_date IS NULL AND TRIM(activity_date_raw) <> '') AS invalid_activity_date_count,
            COUNT(*) FILTER (WHERE ((activity_date < DATE '2015-01-01' OR activity_date > DATE '2017-02-28') AND source_file = 'user_logs')
                                OR ((activity_date < DATE '2017-03-01' OR activity_date > DATE '2017-03-31') AND source_file = 'user_logs_v2')) AS outside_expected_period_count,
            COUNT(*) FILTER (WHERE grain_group_size > 1 AND grain_row_number = 1) AS duplicate_user_date_groups_count,
            COUNT(*) FILTER (WHERE grain_row_number > 1) AS duplicate_user_date_excess_count,
            COUNT(*) FILTER (WHERE num_25 IS NULL OR num_50 IS NULL OR num_75 IS NULL OR num_985 IS NULL OR num_100 IS NULL OR num_unq IS NULL) AS null_event_counter_records_count,
            COUNT(*) FILTER (WHERE num_25 < 0 OR num_50 < 0 OR num_75 < 0 OR num_985 < 0 OR num_100 < 0 OR num_unq < 0) AS negative_event_counter_records_count,
            COUNT(*) FILTER (WHERE total_secs > 0 AND total_secs <= 86400) AS valid_within_24h_count,
            COUNT(*) FILTER (WHERE total_secs < 0) AS negative_duration_count,
            COUNT(*) FILTER (WHERE total_secs = 0) AS zero_duration_count,
            COUNT(*) FILTER (WHERE total_secs IS NULL) AS null_duration_count,
            COUNT(*) FILTER (WHERE total_secs >= 1e12) AS positive_extreme_count,
            COUNT(*) FILTER (WHERE total_secs > 86400 AND total_secs < 1e12 AND ratio <= 660 AND ratio > 0) AS over_24h_ratio_pass_count,
            COUNT(*) FILTER (WHERE (total_secs > 86400 AND total_secs < 1e12) AND (ratio > 660 OR ratio IS NULL OR ratio <= 0)) AS over_24h_ratio_fail_count
        FROM base
        GROUP BY source_file
        ORDER BY source_file
    ''').fetchdf()

    return user_logs_check


def validate_members(
        members_check: pd.DataFrame
) -> None:
    metrics = members_check.iloc[0]

    violations: list[str] = []

    if metrics['member_records_count'] == 0:
        violations.append('Таблица stg_members пуста.')
    if metrics['invalid_msno_count'] > 0:
        violations.append(f'В таблице stg_members присутствует {metrics['invalid_msno_count']} невалидных msno.')
    if metrics['duplicate_msno_excess_count'] > 0:
        violations.append(f'Таблица stg_members содержит {metrics['duplicate_msno_excess_count']} избыточных строк.')
    if metrics['invalid_registration_date_count'] > 0:
        violations.append(f'В таблице stg_members присутствует {metrics['invalid_registration_date_count']} некорректно преобразованных дат.')

    if violations:
        raise RuntimeError(
            'Members gate не пройден:\n'
            + '\n'.join(
                f'- {violation}'
                for violation in violations
            )
        )


def validate_transactions(
        transactions_check: pd.DataFrame
) -> None:
    violations: list[str] = []

    zero_required_metrics = {
        'invalid_msno_count': 'некорректные msno',
        'missing_transaction_date_raw_count': (
            'отсутствующие raw-даты транзакций'
        ),
        'invalid_transaction_date_count': (
            'ошибки преобразования дат транзакций'
        ),
        'missing_membership_expire_date_raw_count': (
            'отсутствующие raw-даты окончания подписки'
        ),
        'invalid_membership_expire_date_count': (
            'ошибки преобразования дат окончания подписки'
        ),
        'invalid_auto_renew_count': (
            'некорректные значения is_auto_renew'
        ),
        'invalid_cancel_count': (
            'некорректные значения is_cancel'
        ),
        'null_actual_amount_paid_count': (
            'NULL в actual_amount_paid'
        ),
        'negative_actual_amount_paid_count': (
            'отрицательные actual_amount_paid'
        ),
    }

    if transactions_check.empty:
        violations.append(
            'audit_transactions не вернула ни одной строки'
        )

    for _, row in transactions_check.iterrows():
        source_file = row['source_file']

        for metric, description in zero_required_metrics.items():
            value = row[metric]

            if value != 0:
                violations.append(f'{source_file}: {description} - {value}')

    if violations:
        raise RuntimeError(
            'Transactions gate не пройден:\n'
            + '\n'.join(
                f'- {violation}'
                for violation in violations
            )
        )


def validate_user_logs(
        user_logs_check: pd.DataFrame
) -> None:
    violations: list[str] = []

    zero_required_metrics = {
        'invalid_msno_count': 'некорректные msno',
        'missing_activity_date_raw_count': (
            'отсутствующие raw-даты активности'
        ),
        'invalid_activity_date_count': (
            'ошибки преобразования дат активности'
        ),
        'outside_expected_period_count': (
            'строки с датами вне допустимого периода'
        ),
        'duplicate_user_date_excess_count': (
            'дублирующиеся строки'
        ),
        'null_event_counter_records_count': (
            'null-значения в логах событий'
        ),
        'negative_event_counter_records_count': (
            'отрицательные значения в логах событий'
        ),
    }

    duration_metrics = [
        'valid_within_24h_count',
        'negative_duration_count',
        'zero_duration_count',
        'null_duration_count',
        'positive_extreme_count',
        'over_24h_ratio_pass_count',
        'over_24h_ratio_fail_count',
    ]

    if user_logs_check.empty:
        violations.append(
            'audit_user_logs не вернула ни одной строки'
        )

    for _, row in user_logs_check.iterrows():
        source_file = row['source_file']

        for metric, description in zero_required_metrics.items():
            value = row[metric]

            if value != 0:
                violations.append(
                    f'{source_file}: {description} - {value}'
                )

        classified_duration_count = row[duration_metrics].sum()

        if classified_duration_count != row['log_records_count']:
            difference = (
                    classified_duration_count
                    - row['log_records_count']
            )

            violations.append(
                f'{source_file}: duration reconciliation '
                f'difference = {difference}'
            )

    if violations:
        raise RuntimeError(
            'User logs gate не пройден:\n'
            + '\n'.join(
                f'- {violation}'
                for violation in violations
            )
        )


def main(
        argv: list[str] | None = None,
) -> None:
    args = parse_args(argv)

    database_path = resolve_path(args.database_path)

    connection = duckdb.connect(
        str(database_path), read_only=True
    )

    try:
        validate_required_view(connection, MEMBERS_VIEW)
        validate_required_view(connection, TRANSACTIONS_VIEW)
        if args.include_user_logs:
            validate_required_view(connection, USER_LOGS_VIEW)

        members_check = audit_members(connection)

        print('== stg_members ==')
        print(members_check.to_string(index=False))

        validate_members(members_check)

        print('stg_members gate: OK')
        print()

        transactions_check = audit_transactions(connection)

        print('== stg_transactions ==')
        print(transactions_check.to_string(index=False))

        validate_transactions(transactions_check)

        print('stg_transactions gate: OK')
        print()

        if args.include_user_logs:
            user_logs_check = audit_user_logs(connection)

            print('== stg_user_logs ==')
            print(user_logs_check.to_string(index=False))

            validate_user_logs(user_logs_check)

            print('stg_user_logs gate: OK')
            print()

        else:
            print(
                'stg_user_logs gate: SKIPPED '
                '(use --include-user-logs)'
            )

    finally:
        connection.close()


if __name__ == '__main__':
    main()
