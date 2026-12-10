import duckdb
from config import DATA_DIR

# PART A. ENVIRONMENT SETUP

# Создаём временную базу DuckDB в памяти.
# Постоянный файл БД на данном этапе не нужен:
# мы исследуем исходные CSV напрямую, без их импорта в таблицы.

con = duckdb.connect(':memory:')

# PART B. SOURCE DATA DISCOVERY

# Исследуем основные источники: профили пользователей,
# историю транзакций и целевую переменную оттока.

files = ['members_v3.csv', 'transactions.csv', 'train.csv']

# Определяем SQL-запросы для изучения структуры,
# количества строк и примеров исходных записей.

desc = '''
    DESCRIBE
    SELECT *
    FROM read_csv(?)
    '''
rows = '''
    SELECT COUNT(*) AS row_count
    FROM read_csv(?)
    '''
first5 = '''
    SELECT *
    FROM read_csv(?)
    LIMIT 5
    '''

# Применяем одинаковые проверки к каждому источнику.
# Передаём путь параметром, не загружая весь CSV в pandas.

for filename in files:
    csv_path = DATA_DIR / filename
    print(f'Исследуем файл: {filename}\n')

    desc_result = con.execute(desc, [str(csv_path)]).fetchdf()
    rows_result = con.execute(rows, [str(csv_path)]).fetchone()
    first5_result = con.execute(first5, [str(csv_path)]).fetchdf()

    print("=== DESCRIBE ===")
    print(desc_result.to_string(index=False))
    print()

    print("=== КОЛИЧЕСТВО СТРОК ===")
    print(f"Всего строк в файле: {rows_result[0]}")
    print()

    print("=== ПЕРВЫЕ 5 СТРОК ТАБЛИЦЫ ===")
    print(first5_result.to_string(index=False))
    print()

con.close()