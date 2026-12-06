import duckdb
from config import DATA_DIR

con = duckdb.connect(':memory:')

# Part A. Key Uniqueness Audit

files = ['members_v3.csv', 'transactions.csv', 'train.csv']

query = '''
    SELECT 
        COUNT(*) AS row_count, 
        COUNT(DISTINCT msno) AS msno_unique, 
        COUNT(*) FILTER (WHERE msno IS NULL) AS null_ids, 
        COUNT(*) - COUNT(DISTINCT msno) AS rows_unique_users_diff
    FROM read_csv(?)
    '''

for filename in files:
    csv_path = DATA_DIR / filename
    print(f'Исследуем файл: {filename}\n:')

    result = con.execute(query, [str(csv_path)]).fetchdf()

    print(result)
    print()

# PART B. TRANSACTION GRANULARITY AUDIT

# Агрегируем исходные транзакции до уровня пользователя.
# Материализуем результат один раз, чтобы повторно использовать
# его в нескольких запросах без повторного чтения большого CSV.

transactions_path = DATA_DIR / 'transactions.csv'

transactions_temp_table = '''
    CREATE TEMP TABLE user_transactions AS
    SELECT 
        msno, 
        COUNT(*) AS trans_count
    FROM read_csv(?)
    GROUP BY msno
'''

# Рассчитываем распределение количества транзакционных записей:
# максимум на пользователя, число пользователей с несколькими
# записями и среднее количество записей на пользователя.
    
summary_query = '''
    SELECT 
        MAX(trans_count) AS max_trans_count, 
        COUNT(*) FILTER (WHERE trans_count > 1) AS more_1_trans_users,
        AVG(trans_count) AS average_trans_count
    FROM user_transactions
'''

# Определяем пять пользователей с наибольшим числом записей.
# Дополнительная сортировка по msno обеспечивает
# воспроизводимый порядок при одинаковом trans_count.

top5_users = '''
    SELECT 
        msno, 
        trans_count
    FROM user_transactions
    ORDER BY trans_count DESC, msno 
    LIMIT 5
'''

con.execute(transactions_temp_table, [str(transactions_path)])

summary_result = con.execute(summary_query).fetchdf()
top5_result = con.execute(top5_users).fetchdf()

print(summary_result.to_string(index=False), top5_result.to_string(index=False), sep='\n')

# Проверяем сохранность исходных строк после группировки:
# сумма trans_count должна равняться COUNT(*) исходного CSV.

partB_recon = '''
    SELECT SUM(trans_count)
    FROM user_transactions
    '''

partB_recon_result = con.execute(partB_recon).fetchone()
print()

print(f'PartB reconcilitation {partB_recon_result[0]}')

# PART C. EXACT DUPLICATE AUDIT

# Группируем транзакции по всем девяти исходным полям,
# чтобы выявить полностью совпадающие записи.
# Сохраняем результат во временную таблицу для повторного
# использования без повторного сканирования исходного CSV.
# occurrences показывает число появлений каждой уникальной комбинации.

trans_patterns_temp_table = '''
    CREATE TEMP TABLE transaction_patterns AS
    SELECT
        msno, 
        payment_method_id, 
        payment_plan_days, 
        plan_list_price, 
        actual_amount_paid,
        is_auto_renew,
        transaction_date,
        membership_expire_date,
        is_cancel,
        COUNT(*) AS occurrences
    FROM read_csv(?)
    GROUP BY ALL
'''

con.execute(trans_patterns_temp_table, [str(transactions_path)])

# Оцениваем масштаб совпадений в исходных данных:
# количество уникальных комбинаций, групп с повторениями,
# общее число избыточных записей и максимум появлений одной комбинации.
# Эти показатели не определяют, являются ли совпадения ошибками.

duplicates_summary = '''
    SELECT 
        COUNT(*) AS unique_patterns,
        COUNT(*) FILTER (WHERE occurrences > 1) AS duplicate_groups,
        SUM(occurrences - 1) AS excess_rows, 
        MAX(occurrences) AS max_occurrences
    FROM transaction_patterns
'''

# Выбираем пять комбинаций с наибольшим числом появлений.
# Исключаем комбинации, встречающиеся только один раз.
# Дополнительная сортировка по msno упорядочивает результаты,
# но не гарантирует однозначный порядок при совпадении остальных ключей сортировки.

top5_duplicated = '''
    SELECT 
        msno, 
        payment_method_id, 
        payment_plan_days, 
        plan_list_price, 
        actual_amount_paid,
        is_auto_renew,
        transaction_date,
        membership_expire_date,
        is_cancel,
        occurrences
    FROM transaction_patterns
    WHERE occurrences > 1
    ORDER BY occurrences DESC, msno
    LIMIT 5
'''

# Проверяем сохранность количества исходных записей после группировки.
# Сумма occurrences должна совпадать с числом строк transactions.csv.
# Проверка подтверждает полноту учёта строк, но не их достоверность.

partC_recon = '''
    SELECT SUM(occurrences)
    FROM transaction_patterns
'''

duplicates_summary_result = con.execute(duplicates_summary).fetchdf()
top5_duplicated_result = con.execute(top5_duplicated).fetchdf()

# Выполняем аналитические запросы к материализованной временной таблице
# и получаем небольшие результирующие наборы в pandas DataFrame.

print('===== DUPLICATES SUMMARY =====', duplicates_summary_result.to_string(index=False), sep='\n')
print()
print('===== TOP5 DUPLICATED =====', top5_duplicated_result.to_string(index=False), sep='\n')
print()

# Получаем результат контрольной сверки как одно числовое значение.

partC_recon_result = con.execute(partC_recon).fetchone()

print(f'PartC reconcilitation {partC_recon_result[0]}')

con.close()