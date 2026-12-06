CREATE OR REPLACE TABLE agg_user_activity_monthly AS

    WITH base AS (
        SELECT
            s.*,
            CAST(DATE_TRUNC('month', activity_date) AS DATE) AS activity_month,
            num_25 + num_50 + num_75 + num_985 + num_100 AS total_track_events_count,
            total_secs / NULLIF((num_25 + num_50 + num_75 + num_985 + num_100), 0) AS seconds_per_event
        FROM stg_user_logs AS s
    ),

    classified AS (
        SELECT
            *,
            CASE
                WHEN
                    (total_secs > 0 AND total_secs <= 86400)
                    OR (
                        total_secs > 86400
                        AND total_secs < 1e12
                        AND total_track_events_count > 0
                        AND seconds_per_event <= 660
                    )
                THEN TRUE
                ELSE FALSE
            END AS is_valid_duration
        FROM base
    )

    SELECT
        msno,
        activity_month,
        MIN(activity_date) AS first_activity_date,
        MAX(activity_date) AS last_activity_date,
        COUNT(*) AS active_days_count,
        SUM(num_25) AS num_25_count,
        SUM(num_50) AS num_50_count,
        SUM(num_75) AS num_75_count,
        SUM(num_985) AS num_985_count,
        SUM(num_100) AS num_100_count,
        SUM(num_unq) AS daily_unique_tracks_sum,
        SUM(total_track_events_count) AS total_track_events_count,
        SUM(CASE
            WHEN is_valid_duration THEN total_secs
            ELSE 0
        END) AS validated_listening_seconds,
        COUNT(*) FILTER (WHERE is_valid_duration) AS valid_duration_records_count,
        COUNT(*) FILTER (WHERE NOT is_valid_duration) AS excluded_duration_records_count
    FROM classified
    GROUP BY msno, activity_month;


CREATE OR REPLACE TABLE agg_user_activity AS

    SELECT
        msno,
        COUNT(*) AS active_months_count,
        SUM(active_days_count) AS active_days_count,
        MIN(first_activity_date) AS first_activity_date,
        MAX(last_activity_date) AS last_activity_date,
        SUM(num_25_count) AS num_25_count,
        SUM(num_50_count) AS num_50_count,
        SUM(num_75_count) AS num_75_count,
        SUM(num_985_count) AS num_985_count,
        SUM(num_100_count) AS num_100_count,
        SUM(daily_unique_tracks_sum) AS daily_unique_tracks_sum,
        SUM(total_track_events_count) AS total_track_events_count,
        SUM(validated_listening_seconds) AS validated_listening_seconds,
        SUM(valid_duration_records_count) AS valid_duration_records_count,
        SUM(excluded_duration_records_count) AS excluded_duration_records_count
    FROM agg_user_activity_monthly
    GROUP BY msno;


CREATE OR REPLACE TABLE agg_user_transactions AS

    SELECT
        msno,
        COUNT(*) AS transaction_records_count,
        COUNT(DISTINCT transaction_date) AS transaction_days_count,
        SUM(actual_amount_paid) AS total_recorded_payment_amount,
        COUNT(*) FILTER (WHERE is_auto_renew = 1) AS auto_renew_records_count,
        COUNT(*) FILTER (WHERE is_cancel = 1) AS cancel_records_count,
        MIN(transaction_date) AS first_transaction_date,
        MAX(transaction_date) AS last_transaction_date,
        MAX(membership_expire_date) AS latest_membership_expire_date
    FROM stg_transactions
    GROUP BY msno;


