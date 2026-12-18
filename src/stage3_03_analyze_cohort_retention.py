import duckdb
import matplotlib.pyplot as plt

from config import ANALYTICS_DB_PATH

from math import sqrt


with duckdb.connect(str(ANALYTICS_DB_PATH), read_only=True) as connection:
    retention_by_cohort = connection.execute('''
        SELECT
            cohort_month,
            month_offset,
            cohort_size,
            retention_pct
        FROM product_cohort_retention
    ''').fetchdf()

    d30_59_activity = connection.execute('''
        SELECT
            cohort_month,
            first_30d_activity_segment,
            segment_users_count,
            returned_users_count,
            d30_59_retention_pct
        FROM product_cohort_d30_59_retention_by_activity
    ''').fetchdf()

retention_pivoted = retention_by_cohort.pivot(index=['cohort_month', 'cohort_size'], columns='month_offset', values='retention_pct').reset_index()

result_retention = retention_pivoted.loc[:, ['cohort_month', 'cohort_size', 1, 2, 3]]

print(result_retention.to_string())

plot_data = (
    result_retention
    .sort_values('cohort_month')
    .reset_index(drop=True)
)

values = plot_data.loc[:, [1, 2, 3]].to_numpy(dtype=float)

row_labels = plot_data['cohort_month'].dt.strftime('%Y-%m')

fig, ax = plt.subplots(figsize=(10, 6))

base_cmap = plt.get_cmap('viridis')
retention_cmap = base_cmap.with_extremes(bad='lightgray')

heatmap = ax.imshow(values, origin='upper', aspect='auto', cmap=retention_cmap)

ax.set_xticks([0, 1, 2], labels=['M+1', 'M+2', 'M+3'])
ax.set_yticks(range(len(row_labels)), labels=row_labels)
ax.set_title('Возвращаемость когорт KKBox')
ax.set_xlabel('Месяц после входа в когорту')
ax.set_ylabel('Месяц первой наблюдаемой активности')
fig.colorbar(heatmap, ax=ax, label='Retention, %')

plt.show()

print()

months_to_explore =d30_59_activity.loc[d30_59_activity['cohort_month'].eq('2015-10-01')
                                    | d30_59_activity['cohort_month'].eq('2016-12-01')].sort_values(['cohort_month', 'first_30d_activity_segment'], ascending=[True, True])

print(months_to_explore.to_string())

d30_59_pivoted  = d30_59_activity.pivot(index='cohort_month', columns='first_30d_activity_segment', values='d30_59_retention_pct').reset_index()
d30_59_pivoted['gap'] = d30_59_pivoted['4+'] - d30_59_pivoted['1']

print(d30_59_pivoted.to_string())
print()


for month, month_rows in months_to_explore.groupby('cohort_month'):
    segments = month_rows.set_index('first_30d_activity_segment')

    returned_4plus = segments.loc['4+', 'returned_users_count']
    returned_1 = segments.loc['1', 'returned_users_count']

    seg_4plus = segments.loc['4+', 'segment_users_count']
    seg_1_plus = segments.loc['1', 'segment_users_count']

    p_4plus = returned_4plus / seg_4plus
    p_1 = returned_1 / seg_1_plus

    delta = p_4plus - p_1

    se = sqrt((p_4plus * (1.0 - p_4plus)) / seg_4plus + (p_1 * (1.0 - p_1)) / seg_1_plus)

    lower_border, upper_border  = delta - 1.96 * se, delta + 1.96 * se

    print(
        f'Разница для {month:%Y-%m} - {delta * 100:.2f} п. п. | '
        f'95%-й интервал от {lower_border * 100:.2f} до {upper_border * 100:.2f} п. п.'
    )



