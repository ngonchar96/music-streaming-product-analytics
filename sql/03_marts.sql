CREATE OR REPLACE TABLE mart_users AS

    WITH first_activity AS (
        SELECT
            msno,
            MIN(activity_month) AS first_observed_activity_month,
            ARG_MIN(active_days_count, activity_month) AS first_month_active_days_count
        FROM agg_user_activity_monthly
        GROUP BY msno
    ),

    user_spine AS (
        SELECT msno FROM stg_members
        UNION
        SELECT msno FROM first_activity
        UNION
        SELECT msno FROM agg_user_transactions
    )

    SELECT
        u.msno,
        m.msno IS NOT NULL AS has_member_record,
        a.msno IS NOT NULL AS has_activity_records,
        t.msno IS NOT NULL AS has_transaction_records,
        a.first_observed_activity_month,
        COALESCE(first_month_active_days_count, 0) AS first_month_active_days_count
    FROM user_spine u
    LEFT JOIN stg_members m USING(msno)
    LEFT JOIN first_activity a USING(msno)
    LEFT JOIN agg_user_transactions t USING(msno);