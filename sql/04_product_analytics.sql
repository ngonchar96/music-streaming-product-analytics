CREATE OR REPLACE TABLE product_monthly_audience AS

    WITH activity_months_detailed AS (
        SELECT
            msno,
            activity_month,
            MIN(activity_month) OVER (PARTITION BY msno) AS first_activity_month,
            LAG(activity_month) OVER (PARTITION BY msno ORDER BY activity_month) AS previous_activity_month,
            LEAD(activity_month) OVER (PARTITION BY msno ORDER BY activity_month) AS next_activity_month,
            MAX(activity_month) OVER () AS max_activity_month
        FROM agg_user_activity_monthly
    ),

    lapsed_by_month AS (
        SELECT
            CAST(activity_month + INTERVAL '1 month' AS DATE) AS activity_month,
            COUNT(*) AS lapsed_users_count
        FROM activity_months_detailed
        WHERE activity_month < max_activity_month
            AND (next_activity_month IS NULL or next_activity_month <> activity_month + INTERVAL '1 month')
        GROUP BY CAST(activity_month + INTERVAL '1 month' AS DATE)
    ),

    mau_base AS (
        SELECT
            activity_month,
            COUNT(*) AS mau,
            COUNT(*) FILTER (WHERE activity_month = first_activity_month) AS first_observed_users_count,
            COUNT(*) FILTER (WHERE activity_month = previous_activity_month + INTERVAL '1 month') AS retained_users_count,
            COUNT(*) FILTER (WHERE activity_month > previous_activity_month + INTERVAL '1 month') AS reactivated_users_count
        FROM activity_months_detailed
        GROUP BY activity_month
    )

    SELECT
        m.activity_month,
        mau,
        LAG(mau) OVER (ORDER BY activity_month) AS previous_month_mau,
        mau - previous_month_mau AS mau_change_count,
        100.0 * (mau - previous_month_mau) / NULLIF(previous_month_mau, 0) AS mau_change_pct,
        first_observed_users_count,
        retained_users_count,
        reactivated_users_count,
        COALESCE(l.lapsed_users_count, 0) AS lapsed_users_count
    FROM mau_base m
    LEFT JOIN lapsed_by_month l USING (activity_month)
    ORDER BY activity_month;


CREATE OR REPLACE TABLE product_monthly_engagement AS

    SELECT
        activity_month,
        AVG(active_days_count) AS avg_active_days_per_user,
        SUM(total_track_events_count) / NULLIF(SUM(active_days_count), 0) AS avg_track_events_per_active_day,
        SUM(daily_unique_tracks_sum) / NULLIF(SUM(active_days_count), 0) AS avg_daily_unique_tracks_per_active_day,
        SUM(validated_listening_seconds) / 60.0 / NULLIF(SUM(valid_duration_records_count), 0) AS avg_validated_listening_minutes_per_active_day,
        100.0 * SUM(valid_duration_records_count) / NULLIF(SUM(valid_duration_records_count + excluded_duration_records_count), 0) AS valid_duration_records_pct,
        SUM(validated_listening_seconds) / 60.0 AS total_valid_minutes_month
    FROM agg_user_activity_monthly
    GROUP BY activity_month;


CREATE OR REPLACE TABLE product_cohort_retention AS
    WITH base AS (
        SELECT
            activity_month,
            msno,
            MIN(activity_month) OVER (PARTITION BY msno) AS cohort_month,
            DATE_DIFF('month', cohort_month, activity_month) AS month_offset
        FROM agg_user_activity_monthly
    ),

    cohorts_active_users AS (
        SELECT
            cohort_month,
            month_offset,
            COUNT(*) AS active_users_count
        FROM base
        GROUP BY cohort_month, month_offset
    ),

    calendar_grid AS (
        SELECT
            cohort_month,
            UNNEST(
            RANGE(
                0, DATE_DIFF('month', cohort_month, (SELECT MAX(activity_month) FROM agg_user_activity_monthly)) + 1
                )
            ) AS month_offset
        FROM cohorts_active_users
        WHERE month_offset = 0
    )

    SELECT
        cohort_month,
        month_offset,
        COALESCE(active_users_count, 0) AS active_users_count,
        MAX(active_users_count) FILTER (WHERE month_offset = 0) OVER (PARTITION BY cohort_month) AS cohort_size,
        100.0 * COALESCE(active_users_count, 0) / NULLIF(cohort_size, 0) AS retention_pct
    FROM calendar_grid
    LEFT JOIN cohorts_active_users USING (cohort_month, month_offset);


CREATE OR REPLACE TABLE product_cohort_m1_retention_by_activity AS

    WITH base AS (
        SELECT
            u.msno,
            first_observed_activity_month AS cohort_month,
            CASE
                WHEN first_month_active_days_count = 1 THEN '1'
                WHEN first_month_active_days_count IN (2, 3) THEN '2-3'
                WHEN first_month_active_days_count >= 4 THEN '4+'
            END AS first_month_activity_segment,
            a.msno IS NOT NULL AS returned_m1
        FROM mart_users u
        LEFT JOIN agg_user_activity_monthly a ON u.msno = a.msno
            AND a.activity_month = u.first_observed_activity_month + INTERVAL '1 month'
        WHERE first_observed_activity_month < (SELECT MAX(activity_month) FROM agg_user_activity_monthly)
    )

    SELECT
        cohort_month,
        first_month_activity_segment,
        COUNT(*) AS segment_users_count,
        COUNT(*) FILTER (WHERE returned_m1) AS returned_users_count,
        100.0 * returned_users_count / NULLIF(segment_users_count, 0) AS m1_retention_pct
    FROM base
    GROUP BY cohort_month, first_month_activity_segment


