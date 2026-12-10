import duckdb
from config import DATA_DIR

con = duckdb.connect(':memory:')

# PART A. TRANSACTION DATE COVERAGE

transaction_files =['transactions.csv', 'transactions_v2.csv']

transactions_coverage_query = '''
    SELECT 
        COUNT(*) AS total_rows,
        MIN(transaction_date) AS min_transaction_date,
        MAX(transaction_date) AS max_transaction_date,
        COUNT(DISTINCT transaction_date) AS unique_dates,
        COUNT(*) FILTER (WHERE transaction_date IS NULL) AS null_dates
    FROM read_csv(?)
'''

for filename in transaction_files:
    csv_path = DATA_DIR / filename
    print(f'Временное покрытие файла {filename}\n:')

    coverage_result = con.execute(transactions_coverage_query, [str(csv_path)]).fetchdf()

    print(coverage_result.to_string(index=False))
    print()

# PART A.2. TRANSACTION PERIOD DISTRIBUTION

# Разделяем записи transactions_v2 по дате транзакции:
# до марта 2017 года и за март 2017 года.
# Проверяем, насколько дополнительная выгрузка содержит
# исторические данные, потенциально пересекающиеся с основным источником.

trans_v2_periods_query = '''
    SELECT
        COUNT(*) FILTER (WHERE transaction_date < 20170301) AS historical_dates,
        COUNT(*) FILTER (WHERE transaction_date BETWEEN 20170301 AND 20170331) AS march_dates,
        (COUNT(*) FILTER (WHERE transaction_date < 20170301)::numeric / COUNT(*)) * 100 AS historical_share_pct,
        (COUNT(*) FILTER (WHERE transaction_date BETWEEN 20170301 AND 20170331)::numeric / COUNT(*)) * 100 AS march_share_pct 
    FROM read_csv(?)
'''

trans_path, trans_v2_path = DATA_DIR / 'transactions.csv', DATA_DIR / 'transactions_v2.csv'

trans_v2_periods_result = con.execute(trans_v2_periods_query, [str(trans_v2_path)]).fetchdf()

print(f'Периодизация transactions_v2\n:')

print(trans_v2_periods_result.to_string(index=False))
print()

# PART B. TRANSACTION SOURCE OVERLAP AUDIT

# Проверяем совместимость схем двух транзакционных источников.
# Сравниваем названия, типы и позиции столбцов в обоих направлениях.
# Пустой результат означает отсутствие обнаруженных различи

similarity_check = '''
WITH t1 AS (
    SELECT column_name, column_type, ROW_NUMBER() OVER() as col_position 
    FROM (DESCRIBE SELECT * FROM read_csv(?))
),
t2 AS (
    SELECT column_name, column_type, ROW_NUMBER() OVER() as col_position 
    FROM (DESCRIBE SELECT * FROM read_csv(?))
)
(SELECT * FROM t1 EXCEPT SELECT * FROM t2)
UNION
(SELECT * FROM t2 EXCEPT SELECT * FROM t1);
'''

similarity_result = con.execute(similarity_check, [str(trans_path), str(trans_v2_path)]).fetchone()

print('Проверка на одинаковый набор столбцов и их порядок:')
print(similarity_result)
print()
# Набор столбцов и их порядок идентичны.

# Проверяем точное пересечение транзакционных записей между двумя источниками.
# overlapping_patterns — количество уникальных комбинаций всех девяти полей,
# присутствующих в обоих файлах.
# matched_row_instances — количество попарно сопоставляемых экземпляров
# с учётом повторений каждой комбинации внутри источников.

overlapping_query = '''
    SELECT COUNT(*) AS overlapping_patterns
    FROM 
    (
    SELECT * FROM read_csv(?)
    INTERSECT
    SELECT * FROM read_csv(?)
    ) AS common_rows
'''
matched_row_query= '''
    SELECT COUNT(*) AS matched_row_instances
    FROM
    (
    SELECT * FROM read_csv(?)
    INTERSECT ALL
    SELECT * FROM read_csv(?)
    )
'''

overlapping_result = con.execute(overlapping_query, [str(trans_path), str(trans_v2_path)]).fetchdf()
matched_result = con.execute(matched_row_query, [str(trans_path), str(trans_v2_path)]).fetchdf()

print('Пересечение transactions и transactions_v2 по всем столбцам:')
print(overlapping_result.to_string(index=False), matched_result.to_string(index=False), sep='\n')
print()
# Сверка исходных CSV подтвердила 0 совпадений по обоим показателям.

# Измеряем пересечение пользовательских баз двух транзакционных источников.
# Сравниваем уникальные msno, исключая NULL и повторные записи пользователей.
# Рассчитываем долю пользователей v2, присутствующих в основном источнике.

users_overlapping_query = '''
    WITH trans_original_user_count AS (
        SELECT DISTINCT msno AS original_users
        FROM read_csv(?)
        WHERE msno IS NOT NULL
    ),
    trans_v2_user_count AS (
        SELECT DISTINCT msno AS v2_users
        FROM read_csv(?)
        WHERE msno IS NOT NULL
    ),
    intersection_users AS (
    SELECT COUNT(*) AS common_users
    FROM
    (SELECT original_users
    FROM trans_original_user_count
    INTERSECT
    SELECT v2_users
    FROM trans_v2_user_count) AS users_inter
    )
    
    SELECT
        (SELECT COUNT(*) FROM trans_original_user_count) AS original_users,
        (SELECT COUNT(*) FROM trans_v2_user_count) AS v2_users,
        i.common_users,
        i.common_users / (SELECT COUNT(*) FROM trans_v2_user_count) * 100 AS v2_users_overlap_pct
    FROM intersection_users i
'''

print('Пересечение между transaction и transaction_v2 по msno:')
users_overlapping_result = con.execute(users_overlapping_query, [str(trans_path), str(trans_v2_path)]).fetchdf()
print(users_overlapping_result.to_string(index=False))
print()

# Проверяем пересечение на уровне уникальных пар (msno, transaction_date).
# Исключаем NULL в ключевых полях и повторные операции в одну дату.
# Оцениваем долю совпадающих пар относительно всех пар в v2.

user_date_overlapping_query = '''
    WITH trans_original_userdate_count AS (
        SELECT DISTINCT msno AS original_users, transaction_date AS original_dates
        FROM read_csv(?)
        WHERE msno IS NOT NULL AND transaction_date IS NOT NULL
    ),
    trans_v2_userdate_count AS (
        SELECT DISTINCT msno AS v2_users, transaction_date AS v2_dates
        FROM read_csv(?)
        WHERE msno IS NOT NULL AND transaction_date IS NOT NULL
    ),
    intersection_userdate AS (
    SELECT COUNT(*) AS common_user_dates
    FROM
    (SELECT original_users, original_dates
    FROM trans_original_userdate_count
    INTERSECT
    SELECT v2_users, v2_dates
    FROM trans_v2_userdate_count) AS users_inter_dates
    )

    SELECT
        (SELECT COUNT(*) FROM trans_original_userdate_count) AS original_user_dates,
        (SELECT COUNT(*) FROM trans_v2_userdate_count) AS v2_user_dates,
        iud.common_user_dates,
        iud.common_user_dates / (SELECT COUNT(*) FROM trans_v2_userdate_count) * 100 AS v2_user_dates_overlap_pct
    FROM intersection_userdate iud
'''

print('Пересечение между transaction и transaction_v2 по msno, transaction_date:')
userdates_overlapping_result = con.execute(user_date_overlapping_query, [str(trans_path), str(trans_v2_path)]).fetchdf()
print(userdates_overlapping_result.to_string(index=False))
print()

# Оцениваем пересечение уникальных пар (msno, transaction_date)
# только в общем историческом периоде двух источников.
# Исключаем март 2017 года, отсутствующий в transactions.csv,
# чтобы сравнение не искажалось различиями во временном покрытии.

unique_userdated_historical_v2_query = '''
    WITH historical_v2 AS (
    SELECT *
    FROM read_csv(?)
    WHERE transaction_date < 20170301
    ),
    
    unique_historical_pairs_v2 AS (
    SELECT DISTINCT msno, transaction_date
    FROM historical_v2
    WHERE msno IS NOT NULL
    ),
    
    hist_pairs_overlap AS (
    (SELECT * FROM unique_historical_pairs_v2)
    
    INTERSECT
    
    (SELECT DISTINCT msno, transaction_date 
    FROM read_csv(?)
    WHERE msno IS NOT NULL)
    ),
    
    count_metrics AS (
    SELECT
        (SELECT COUNT(*) FROM historical_v2) AS historical_v2_rows,
        (SELECT COUNT(*) FROM unique_historical_pairs_v2) AS historical_v2_user_dates,
        (SELECT COUNT(*) FROM hist_pairs_overlap) AS historical_common_user_dates
    )
    
    SELECT 
        historical_v2_rows,
        historical_v2_user_dates,
        historical_common_user_dates,
        historical_common_user_dates / historical_v2_user_dates * 100 AS historical_overlap_pct
    FROM count_metrics
'''

unique_userdated_historical_v2_result = con.execute(unique_userdated_historical_v2_query, [str(trans_v2_path), str(trans_path)]).fetchdf()

print('Пересечение между transaction и transaction_v2 по msno, transaction_date до 2017-03-01:')
print(unique_userdated_historical_v2_result.to_string(index=False))
print()

con.close()
