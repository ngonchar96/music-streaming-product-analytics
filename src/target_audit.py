import duckdb
from config import DATA_DIR

con = duckdb.connect(':memory:')

train_files = ['train.csv', 'train_v2.csv']

# PART A. CHURN TARGET QUALITY AUDIT

# Проверяем уникальность пользовательских идентификаторов,
# полноту и допустимость значений целевой переменной.
# Оцениваем распределение классов и долю оттока
# отдельно для двух временных когорт.

base_analytics_query = '''
    SELECT 
        COUNT(*) AS total_rows, 
        COUNT(DISTINCT msno) AS unique_users,
        COUNT(*) FILTER (WHERE msno IS NULL) AS null_users,
        COUNT(*) FILTER (WHERE is_churn IS NULL) AS null_targets,
        COUNT(*) FILTER (WHERE is_churn NOT IN (0, 1)) AS invalid_targets,
        COUNT(*) FILTER (WHERE is_churn = 1) AS churned_users,
        COUNT(*) FILTER (WHERE is_churn = 0) AS retained_users,
        COUNT(*) FILTER (WHERE is_churn = 1) / COUNT(*) FILTER (WHERE is_churn IN (0, 1)) * 100 AS churn_rate_pct
    FROM read_csv(?)
'''

for filename in train_files:
    print(f'Базовая аналитика {filename}')
    csv_path = DATA_DIR / filename

    result = con.execute(base_analytics_query, [str(csv_path)]).fetchdf()

    print(result.to_string(index=False))
    print()

# PART B. TARGET COHORT USER OVERLAP

# Измеряем пересечение пользователей февральской и мартовской
# целевых когорт и долю общих пользователей в каждой выборке.
# Результат учитываем при проектировании временных ML-наблюдений:
# один пользователь может присутствовать в нескольких периодах.

train_original_path = DATA_DIR / 'train.csv'
train_v2_path = DATA_DIR / 'train_v2.csv'

shared_users_query = '''
    WITH shared_users AS (
    (SELECT msno
    FROM read_csv(?))
    
    INTERSECT
    
    (SELECT msno
    FROM read_csv(?))
    ),
    
    shared_quantity AS (
    SELECT COUNT(*) AS shared_users_count
    FROM shared_users
    )
    
    SELECT 
        shared_users_count,
        shared_users_count / (SELECT COUNT(DISTINCT msno) FROM read_csv(?)) * 100 AS train_original_overlap_pct,
        shared_users_count / (SELECT COUNT(DISTINCT msno) FROM read_csv(?)) * 100 AS train_v2_overlap_pct
    FROM shared_quantity
'''

print('Пересечение train и train_v2 по пользователям:')
users_overlapping_result = con.execute(shared_users_query, [str(train_original_path), str(train_v2_path),str(train_original_path), str(train_v2_path)]).fetchdf()

print(users_overlapping_result.to_string(index=False))

con.close()