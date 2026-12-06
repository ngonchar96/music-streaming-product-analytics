import pandas as pd
import duckdb
import matplotlib.pyplot as plt

from config import ANALYTICS_DB_PATH

with duckdb.connect(str(ANALYTICS_DB_PATH), read_only=True) as connection:
    monthly = connection.execute('''
        SELECT
            activity_month,
            mau,
            previous_month_mau,
            mau_change_count,
            mau_change_pct,
            first_observed_users_count,
            retained_users_count,
            reactivated_users_count,
            lapsed_users_count
        FROM product_monthly_audience
    ''').fetchdf()

    engagement = connection.execute('''
        SELECT
            activity_month,
            avg_active_days_per_user,
            avg_track_events_per_active_day,
            avg_daily_unique_tracks_per_active_day,
            avg_validated_listening_minutes_per_active_day,
            valid_duration_records_pct
        FROM product_monthly_engagement
    ''').fetchdf()

monthly_sorted = monthly.sort_values('activity_month')

mau_base = monthly_sorted[['activity_month', 'mau', 'mau_change_count', 'mau_change_pct']]

print(mau_base)
print()

_, ax = plt.subplots(figsize=(10, 4))

ax.plot(
    monthly_sorted['activity_month'],
    monthly_sorted['mau'] / 1000,
    marker='o'
)

ax.set_title('Динамика MAU по месяцам')
ax.set_xlabel('Месяц')
ax.set_ylabel('MAU, тыс. пользователей')

max_growth_decline_result = monthly_sorted.loc[monthly_sorted['mau_change_count'].agg(['idxmax', 'idxmin'])]

print(max_growth_decline_result.to_string(index=False))
print()

engagement_sorted = engagement.sort_values('activity_month')

_, (ax_days, ax_minutes) = plt.subplots(
    nrows=2, ncols=1, sharex=True, figsize=(10, 6)
)

ax_days.plot(
    engagement_sorted['activity_month'],
    engagement_sorted['avg_active_days_per_user'],
    marker='o'
)

ax_minutes.plot(
    engagement_sorted['activity_month'],
    engagement_sorted['avg_validated_listening_minutes_per_active_day'],
    marker='o'
)

ax_days.set_title('Динамика частоты использования по месяцам')
ax_days.set_ylabel('Активные дни на пользователя')

ax_minutes.set_title('Динамика времени прослушивания по месяцам')
ax_minutes.set_xlabel('Месяц')
ax_minutes.set_ylabel('Минуты на активный день')

selected_months = max_growth_decline_result['activity_month']
previous_months = selected_months - pd.DateOffset(months=1)

months_to_compare = pd.concat([selected_months, previous_months], ignore_index=True)

engagement_result = engagement_sorted.loc[engagement_sorted['activity_month'].isin(months_to_compare)]

print(engagement_result.to_string(index=False))
print()

mnths = pd.to_datetime(['2015-01-01', '2017-03-01', '2016-04-01', '2016-11-01'])
eng = engagement_sorted.loc[engagement_sorted['activity_month'].isin(mnths)]
print(eng.to_string(index=False))
print()

mau_total_minutes_relation = (mau_base[['activity_month', 'mau', 'mau_change_pct']]
                              .merge(engagement_sorted[['activity_month', 'avg_active_days_per_user',
                                      'avg_validated_listening_minutes_per_active_day']], on='activity_month'))

mau_total_minutes_relation['total_valid_minutes_month'] = (mau_total_minutes_relation['mau']
                                                                * mau_total_minutes_relation['avg_active_days_per_user']
                                                                * mau_total_minutes_relation['avg_validated_listening_minutes_per_active_day'])

mau_total_minutes_relation = mau_total_minutes_relation.sort_values('activity_month')
mau_total_minutes_relation['minutes_pct_change'] = mau_total_minutes_relation['total_valid_minutes_month'].pct_change() * 100

_, ax_change = plt.subplots(figsize=(10, 4))
months_change_line = mau_total_minutes_relation['activity_month']

ax_change.plot(
    months_change_line, mau_total_minutes_relation['mau_change_pct'],
    marker='o', label = 'MAU'
)

ax_change.plot(
    months_change_line, mau_total_minutes_relation['minutes_pct_change'],
    marker='s', linestyle='--', label = 'Суммарные минуты'
)

ax_change.axhline(0, color='gray', linewidth=1)
ax_change.set_title('Месячная динамика MAU и времени прослушивания')
ax_change.set_xlabel('Месяц')
ax_change.set_ylabel('Изменение к предыдущему месяцу, %')
ax_change.legend()

opposite_change_mau_minutes = mau_total_minutes_relation.loc[(mau_total_minutes_relation['mau_change_pct'].lt(0)
                                                             & mau_total_minutes_relation['minutes_pct_change'].gt(0))
                                                             | (mau_total_minutes_relation['mau_change_pct'].gt(0)
                                                             & mau_total_minutes_relation['minutes_pct_change'].lt(0))]

print(opposite_change_mau_minutes.to_string(index=False))

plt.show()
