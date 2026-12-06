import duckdb
from config import DATA_DIR

con = duckdb.connect(':memory:')

logs_list = ['user_logs.csv', 'user_logs_v2.csv']

desc = '''
    DESCRIBE
    SELECT *
    FROM read_csv(?)
    '''

base_analytics_query = '''
    SELECT 
        COUNT(*) AS total_rows,
        COUNT(DISTINCT msno) AS unique_users,
        MIN(date) AS min_date,
        MAX(date) AS max_date,
        COUNT(DISTINCT date) AS unique_dates,
        COUNT(*) FILTER (WHERE msno IS NULL) AS null_users,
        COUNT(*) FILTER (WHERE date IS NULL) AS null_dates
    FROM read_csv(?)
'''

grain_validation_query = '''
    WITH pairs AS (
    SELECT 
        msno,
        date,
        COUNT(*) AS total_pairs
    FROM read_csv(?)
    WHERE msno IS NOT NULL AND date IS NOT NULL
    GROUP BY msno, date
    HAVING COUNT(*) > 1
    )
    
    SELECT
        COUNT(total_pairs) AS duplicate_user_date_groups,
        COALESCE(SUM(total_pairs - 1), 0) AS excess_user_date_rows
    FROM pairs
'''

for filename in logs_list:
    csv_path = DATA_DIR / filename

    print(f'Исследуем {filename}:')

    desc_result = con.execute(desc, [str(csv_path)]).fetchdf()
    base_result = con.execute(base_analytics_query, [str(csv_path)]).fetchdf()
    grain_result = con.execute(grain_validation_query, [str(csv_path)]).fetchdf()

    assert base_result["total_rows"].iloc[0] > 0, (
        f"{filename}: файл не содержит строк"
    )

    assert base_result["null_users"].iloc[0] == 0, (
        f"{filename}: обнаружены NULL в msno"
    )

    assert base_result["null_dates"].iloc[0] == 0, (
        f"{filename}: обнаружены NULL в date"
    )

    print(f'Структура {filename}:')
    print(desc_result.to_string(index=False))
    print()
    print(f'Сводка данных {filename}:')
    print(base_result.to_string(index=False))
    print()
    print(f'Анализ дублирования пар msno-date {filename}:')
    print(grain_result.to_string(index=False))
    print()

con.close()