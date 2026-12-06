import duckdb

from config import ANALYTICS_DB_PATH
from config import PROCESSED_DIR

with duckdb.connect(str(ANALYTICS_DB_PATH), read_only=True) as connection:
    audience = connection.execute('''
        SELECT
            activity_month,
            mau,
            mau_change_count,
            mau_change_pct,
            first_observed_users_count,
            reactivated_users_count,
            lapsed_users_count
        FROM product_monthly_audience
        ORDER BY activity_month
    ''').fetchdf()

    engagement = connection.execute('''
        SELECT
            e.activity_month,
            e.avg_active_days_per_user,
            e.avg_validated_listening_minutes_per_active_day,
            a.mau,
            a.mau_change_pct
        FROM product_monthly_engagement e
        LEFT JOIN product_monthly_audience a USING (activity_month)
        ORDER BY activity_month
    ''').fetchdf()

    retention = connection.execute('''
        SELECT
            r.cohort_month,
            r.cohort_size,
            h.month_offset,
            r2.active_users_count,
            r2.retention_pct
        FROM product_cohort_retention r
        CROSS JOIN (VALUES (1), (2), (3)) AS h(month_offset)
        LEFT JOIN product_cohort_retention r2 ON r.cohort_month = r2.cohort_month AND h.month_offset = r2.month_offset
        WHERE r.month_offset = 0
        ORDER BY cohort_month, month_offset
    ''').fetchdf()

    m1_retention = connection.execute('''
        SELECT
            cohort_month,
            first_month_activity_segment,
            segment_users_count,
            returned_users_count,
            m1_retention_pct
        FROM product_cohort_m1_retention_by_activity
        ORDER BY cohort_month, first_month_activity_segment
    ''').fetchdf()

output_path_audience = PROCESSED_DIR / 'bi_monthly_audience.csv'
audience.to_csv(output_path_audience, index=False)

engagement['total_valid_minutes_month'] = (engagement['mau']
                                           * engagement['avg_active_days_per_user']
                                           * engagement['avg_validated_listening_minutes_per_active_day'])
engagement['minutes_pct_change'] = engagement['total_valid_minutes_month'].pct_change() * 100

output_path_engagement = PROCESSED_DIR / 'bi_monthly_engagement.csv'
engagement.to_csv(output_path_engagement, index=False)

output_path_retention = PROCESSED_DIR / 'bi_cohort_retention.csv'
retention.to_csv(output_path_retention, index=False)

output_path_m1_retention = PROCESSED_DIR / 'bi_cohort_m1_retention_by_activity.csv'
m1_retention.to_csv(output_path_m1_retention, index=False)
