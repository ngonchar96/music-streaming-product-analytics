from pathlib import Path

import duckdb
import pandas as pd

from config import ANALYTICS_DB_PATH
from stage2_04_check_user_mart import validate_required_relation


PRODUCT_MONTHLY_AUDIENCE_TABLE = 'product_monthly_audience'
PRODUCT_MONTHLY_ENGAGEMENT_TABLE = 'product_monthly_engagement'
PRODUCT_COHORT_RETENTION = 'product_cohort_retention'
PRODUCT_D30_59_RETENTION = 'product_cohort_d30_59_retention_by_activity'
MART_USERS_TABLE = 'mart_users'
ACTIVITY_MONTHLY_TABLE = 'agg_user_activity_monthly'

zero_audience_metrics = {
        'invalid_month_count': (
            'NULL или не являющиеся первым числом месяца даты в activity_month'
        ),
        'duplicate_month_excess_count': (
            'cтроки сверх одной на activity_month'
        ),
        'mau_components_mismatch_count': (
            'NULL или неверно посчитанный mau'
        ),
        'previous_mau_components_mismatch_count': (
            'неверный previous_month_mau, lapsed_users_count или разрыв месячного ряда'
        ),
        'mau_change_mismatch_count': (
            'неверное изменение MAU в пользователях или процентах'
        )
    }

zero_engagement_metrics = {
        'duplicate_month_excess_count': (
            'cтроки сверх одной на activity_month'
        ),
        'month_coverage_mismatch_count': (
            'несовпадение уникальных дат с monthly_audience'
        ),
        'invalid_engagement_value_count': (
            'NULL или отрицательные значения в показателях активности'
        ),
        'invalid_duration_pct_count': (
            'процентные показатели NULL или вне диапазона 0-100'
        ),
        'invalid_duration_metrics_count': (
            'средняя или суммарная длительность расходится с месячным агрегатом'
        )
    }

zero_cohort_retention_metrics = {
        'duplicate_key_excess_count': (
            'cтроки сверх одной на пару когорта-номер месяца'
        ),
        'cohort_grid_mismatch_count': (
            'несовпадение количества пар с ожидаемой сеткой месяцев'
        ),
        'cohort_size_mismatch_count': (
            'строки имеют размер когорты отличный от first_observed_users_count или NULL'
        ),
        'invalid_retention_count': (
            'нарушения правил числителя или процента'
        )
    }

zero_d30_59_retention_metrics = {
        'duplicate_key_excess_count': (
            'cтроки сверх одной на пару когорта-cегмент'
        ),
        'invalid_segment_count': (
            'недопустимое значение сегмента активности'
        ),
        'invalid_d30_59_retention_count': (
            'неверные процент или составляющие формулы расчета'
        ),
        'segment_mismatch_count': (
            'расхождение в численности сегментов или числе вернувшихся либо отсутствующий сегмент'
        )
    }


def resolve_path(
        path: Path
) -> Path:
    resolved_path = path.resolve()

    if not resolved_path.is_file():
        raise FileNotFoundError(
            f'Не найден файл базы DuckDB: {resolved_path}'
        )

    return resolved_path


def audit_monthly_audience(
        connection: duckdb.DuckDBPyConnection
) -> pd.DataFrame:
    return connection.execute('''
        WITH monthly AS (
            SELECT
                *,
                LAG(activity_month) OVER calendar_order AS prior_activity_month,
                LAG(mau) OVER calendar_order AS expected_previous_mau,
                mau - expected_previous_mau AS expected_change_count,
                100.0 * expected_change_count / NULLIF(expected_previous_mau, 0)
                    AS expected_change_pct
            FROM product_monthly_audience
            WINDOW calendar_order AS (ORDER BY activity_month)
        )
        SELECT
            COUNT(*) AS months_count,
            COUNT(*) FILTER (
                WHERE activity_month IS NULL OR activity_month <> DATE_TRUNC('month', activity_month)
            ) AS invalid_month_count,
            COUNT(activity_month) - COUNT(DISTINCT activity_month) AS duplicate_month_excess_count,
            COUNT(*) FILTER (
                WHERE mau IS NULL 
                    OR mau IS DISTINCT FROM (first_observed_users_count + retained_users_count + reactivated_users_count)
            ) AS mau_components_mismatch_count,
            COUNT(*) FILTER (
                WHERE previous_month_mau IS DISTINCT FROM expected_previous_mau
                    OR (
                        prior_activity_month IS NULL
                        AND lapsed_users_count IS DISTINCT FROM 0
                    )
                    OR (
                        prior_activity_month IS NOT NULL AND (
                            activity_month <> prior_activity_month + INTERVAL '1 month'
                            OR previous_month_mau IS DISTINCT FROM (
                                retained_users_count + lapsed_users_count
                            )
                        )
                    )
            ) AS previous_mau_components_mismatch_count,
            COUNT(*) FILTER (
                WHERE mau_change_count IS DISTINCT FROM expected_change_count
                    OR (mau_change_pct IS NULL) <> (expected_change_pct IS NULL)
                    OR NOT ISFINITE(mau_change_pct)
                    OR ABS(mau_change_pct - expected_change_pct) > 1e-8
            ) AS mau_change_mismatch_count
        FROM monthly
    ''').fetchdf()


def audit_monthly_engagement(
        connection: duckdb.DuckDBPyConnection
) -> pd.DataFrame:
    return connection.execute('''
        WITH expected_duration AS (
            SELECT
                activity_month,
                SUM(validated_listening_seconds) / 60.0 AS expected_total_minutes,
                SUM(validated_listening_seconds) / 60.0
                    / NULLIF(SUM(valid_duration_records_count), 0) AS expected_avg_minutes
            FROM agg_user_activity_monthly
            GROUP BY activity_month
        )
        SELECT
            COUNT(*) AS months_count,
            COUNT(activity_month) - COUNT(DISTINCT activity_month) AS duplicate_month_excess_count,
            (
                SELECT COUNT(*) FROM (
                (SELECT activity_month FROM product_monthly_engagement EXCEPT SELECT activity_month FROM product_monthly_audience)
                UNION ALL
                (SELECT activity_month FROM product_monthly_audience EXCEPT SELECT activity_month FROM product_monthly_engagement)
                )
            ) AS month_coverage_mismatch_count,
            COUNT(*) FILTER (
                WHERE (avg_active_days_per_user + avg_track_events_per_active_day
                       + avg_daily_unique_tracks_per_active_day) IS NULL
                    OR avg_active_days_per_user < 0
                    OR avg_track_events_per_active_day < 0
                    OR avg_daily_unique_tracks_per_active_day < 0
                ) AS invalid_engagement_value_count,
            COUNT(*) FILTER (
                WHERE valid_duration_records_pct IS NULL
                    OR valid_duration_records_pct < 0
                    OR valid_duration_records_pct > 100
            ) AS invalid_duration_pct_count,
            COUNT(*) FILTER (
                WHERE expected_duration.activity_month IS NULL
                    OR total_valid_minutes_month IS NULL
                    OR NOT ISFINITE(total_valid_minutes_month)
                    OR ABS(total_valid_minutes_month - expected_total_minutes)
                        > GREATEST(1e-8, ABS(expected_total_minutes) * 1e-12)
                    OR (avg_validated_listening_minutes_per_active_day IS NULL)
                        <> (expected_avg_minutes IS NULL)
                    OR NOT ISFINITE(avg_validated_listening_minutes_per_active_day)
                    OR ABS(avg_validated_listening_minutes_per_active_day - expected_avg_minutes) > 1e-8
            ) AS invalid_duration_metrics_count
        FROM product_monthly_engagement
        LEFT JOIN expected_duration USING (activity_month)
    ''').fetchdf()


def audit_cohort_retention(
        connection: duckdb.DuckDBPyConnection
) -> pd.DataFrame:
    return connection.execute('''
        WITH expected_grid AS (
        SELECT
            activity_month AS cohort_month,
            UNNEST(RANGE(
                0,
                DATE_DIFF('month', activity_month, (
                    SELECT MAX(activity_month)
                    FROM product_monthly_audience
                )) + 1
            )) AS month_offset
        FROM product_monthly_audience
        WHERE first_observed_users_count > 0
        ),
        
        actual_grid AS (
            SELECT 
                cohort_month,
                month_offset
            FROM product_cohort_retention
        )
    
        SELECT
            COUNT(*) AS rows_count,
            (
                SELECT COUNT(*) - COUNT(DISTINCT (cohort_month, month_offset))
                FROM actual_grid
                WHERE cohort_month IS NOT NULL
                    AND month_offset IS NOT NULL
            ) AS duplicate_key_excess_count,
        (
            SELECT COUNT(*)
            FROM (
                (SELECT cohort_month, month_offset FROM expected_grid
                EXCEPT
                SELECT cohort_month, month_offset FROM actual_grid
                )
                UNION ALL
                (
                SELECT cohort_month, month_offset FROM actual_grid
                EXCEPT
                SELECT cohort_month, month_offset FROM expected_grid
                )
            )
        ) AS cohort_grid_mismatch_count,
            COUNT(*) FILTER (WHERE r.cohort_size IS DISTINCT FROM a.first_observed_users_count
                OR r.cohort_size IS NULL) AS cohort_size_mismatch_count,
            COUNT(*) FILTER (
            WHERE active_users_count < 0 
                OR active_users_count > cohort_size
                OR (active_users_count <> cohort_size AND month_offset = 0)
                OR (retention_pct + active_users_count + cohort_size) IS NULL
                OR ABS(retention_pct - 100 * active_users_count / cohort_size) > 1e-8
            ) AS invalid_retention_count
        FROM product_cohort_retention AS r
        LEFT JOIN product_monthly_audience AS a
            ON r.cohort_month = a.activity_month
    ''').fetchdf()


def audit_cohort_d30_59_retention_by_activity(
        connection: duckdb.DuckDBPyConnection
) -> pd.DataFrame:
    return connection.execute('''
    WITH expected_segments AS (
        SELECT
            first_observed_activity_month AS cohort_month,
            CASE
                WHEN first_30d_active_days_count = 1 THEN '1'
                WHEN first_30d_active_days_count IN (2, 3) THEN '2-3'
                WHEN first_30d_active_days_count >= 4 THEN '4+'
            END AS first_30d_activity_segment,
            COUNT(*) AS expected_segment_users_count,
            COUNT(*) FILTER (WHERE returned_d30_59) AS expected_returned_users_count
        FROM mart_users
        WHERE first_30d_active_days_count IS NOT NULL
        GROUP BY cohort_month, first_30d_activity_segment
    ),
    
    cohort_mismatch AS (
        SELECT
            cohort_month,
            first_30d_activity_segment
        FROM expected_segments e
        FULL OUTER JOIN product_cohort_d30_59_retention_by_activity p USING (cohort_month, first_30d_activity_segment)
        WHERE e.cohort_month IS NULL
            OR p.cohort_month IS NULL
            OR expected_segment_users_count IS DISTINCT FROM segment_users_count
            OR expected_returned_users_count IS DISTINCT FROM returned_users_count
    )
    
    SELECT
        COUNT(*) AS rows_count,
        COUNT(*) FILTER (WHERE cohort_month IS NOT NULL AND first_30d_activity_segment IS NOT NULL)
            - COUNT(DISTINCT (cohort_month, first_30d_activity_segment)) 
                FILTER (WHERE cohort_month IS NOT NULL AND first_30d_activity_segment IS NOT NULL) 
                AS duplicate_key_excess_count,
        COUNT(*) FILTER (WHERE first_30d_activity_segment IS NULL 
                            OR first_30d_activity_segment NOT IN ('1', '2-3', '4+')) AS invalid_segment_count,
        COUNT(*) FILTER (WHERE segment_users_count IS NULL 
                            OR returned_users_count IS NULL
                            OR d30_59_retention_pct IS NULL
                            OR segment_users_count <= 0
                            OR returned_users_count < 0 
                            OR returned_users_count > segment_users_count
                            OR ABS(d30_59_retention_pct - 100 * returned_users_count / segment_users_count) > 1e-8
                        ) AS invalid_d30_59_retention_count,
        (SELECT COUNT(*) FROM cohort_mismatch) AS segment_mismatch_count
    FROM product_cohort_d30_59_retention_by_activity
    ''').fetchdf()


def validate_audit(
        check: pd.DataFrame,
        table_name: str,
        zero_metrics: dict[str, str]
) -> None:
    if check.empty:
        raise RuntimeError(
            f'{table_name} не вернула результат.'
        )

    metrics = check.iloc[0]
    violations: list[str] = []

    zero_metrics_dict = zero_metrics

    total_count = metrics.iloc[0]

    if total_count <= 0:
        violations.append(f'{metrics.index[0]} = {total_count}, ожидалось больше 0')

    for metric, description in zero_metrics_dict.items():
        value = metrics[metric]
        if value != 0:
            violations.append(
                f'{metric} = {value} - {description}'
            )

    if violations:
        raise RuntimeError(
            f'{table_name} gate не пройден:\n'
            + '\n'.join(
                f'- {violation}'
                for violation in violations
            )
        )


def main() -> None:
    database_path = resolve_path(ANALYTICS_DB_PATH)

    connection = duckdb.connect(str(database_path), read_only=True)

    required_relations = {
        PRODUCT_MONTHLY_AUDIENCE_TABLE: 'BASE TABLE',
        PRODUCT_MONTHLY_ENGAGEMENT_TABLE: 'BASE TABLE',
        PRODUCT_COHORT_RETENTION: 'BASE TABLE',
        PRODUCT_D30_59_RETENTION: 'BASE TABLE',
        MART_USERS_TABLE: 'BASE TABLE',
        ACTIVITY_MONTHLY_TABLE: 'BASE TABLE'
    }

    try:
        for relation_name, expected_relation_type in required_relations.items():
            validate_required_relation(
                connection,
                relation_name,
                expected_relation_type
            )

        audience_check = audit_monthly_audience(connection)

        print('== product_monthly_audience ==')
        print(audience_check.to_string(index=False))

        validate_audit(audience_check,
                       PRODUCT_MONTHLY_AUDIENCE_TABLE,
                       zero_audience_metrics)

        print('product monthly audience gate: OK')

        engagement_check = audit_monthly_engagement(connection)

        print('== product_monthly_engagement ==')
        print(engagement_check.to_string(index=False))

        validate_audit(engagement_check,
                       PRODUCT_MONTHLY_ENGAGEMENT_TABLE,
                       zero_engagement_metrics)

        print('product monthly engagement gate: OK')

        cohort_retention_check = audit_cohort_retention(connection)

        print('== product_cohort_retention ==')
        print(cohort_retention_check.to_string(index=False))

        validate_audit(cohort_retention_check,
                       PRODUCT_COHORT_RETENTION,
                       zero_cohort_retention_metrics)

        print('cohort retention check gate: OK')

        segment_retention_check = audit_cohort_d30_59_retention_by_activity(connection)

        print(f'== {PRODUCT_D30_59_RETENTION} ==')
        print(segment_retention_check.to_string(index=False))

        validate_audit(segment_retention_check,
                       PRODUCT_D30_59_RETENTION,
                       zero_d30_59_retention_metrics)

        print('d30_59_retention check gate: OK')

    finally:
        connection.close()


if __name__ == '__main__':
    main()
