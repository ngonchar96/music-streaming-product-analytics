CREATE OR REPLACE TABLE mart_users AS

    WITH first_activity AS (
        SELECT
            msno,
            first_activity_date,
            CAST(DATE_TRUNC('month', first_activity_date) AS DATE) AS first_observed_activity_month,
            MAX(last_activity_date) OVER () - first_activity_date >= 59 AS has_full_window
        FROM agg_user_activity
    ),

    activity_window AS (
        SELECT
            f.msno,
            COUNT(*) FILTER (WHERE l.activity_date - f.first_activity_date BETWEEN 0 AND 29) AS first_30d_active_days_count,
            BOOL_OR(l.activity_date - f.first_activity_date BETWEEN 30 AND 59) AS returned_d30_59
        FROM first_activity f INNER JOIN stg_user_logs l
            ON f.msno = l.msno
            AND l.activity_date - f.first_activity_date BETWEEN 0 AND 59
            AND f.has_full_window
        GROUP BY f.msno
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
        first_30d_active_days_count,
        returned_d30_59
    FROM user_spine u
    LEFT JOIN stg_members m USING(msno)
    LEFT JOIN first_activity a USING(msno)
    LEFT JOIN activity_window USING (msno)
    LEFT JOIN agg_user_transactions t USING(msno);