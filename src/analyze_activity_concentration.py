import duckdb

from config import ANALYTICS_DB_PATH

with duckdb.connect(str(ANALYTICS_DB_PATH), read_only=True) as connection:
    upper_10per_users = connection.execute('''
        WITH percentile_90_sec AS (
            SELECT
                quantile_cont(validated_listening_seconds, 0.9) AS pr_90
            FROM agg_user_activity
        )
        
        SELECT
            100.0 * COUNT(msno) FILTER (WHERE validated_listening_seconds >= pr_90) / COUNT(msno) AS upper_users_pct,
            100.0 * SUM(active_days_count) FILTER (WHERE validated_listening_seconds >= pr_90) / SUM(active_days_count) AS upper_active_days_pct,
            100.0 * SUM(validated_listening_seconds) FILTER (WHERE validated_listening_seconds >= pr_90) / SUM(validated_listening_seconds) AS upper_listening_seconds_pct
        FROM agg_user_activity a
        CROSS JOIN percentile_90_sec p
    ''').fetchdf()

print(upper_10per_users.to_string(index=False))
