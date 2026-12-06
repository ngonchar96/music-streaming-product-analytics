import duckdb
from config import DATA_DIR

con = duckdb.connect(':memory:')

# PART A. TARGET COHORT SOURCE COVERAGE

train_path, train_v2_path, members_path, transactions_path, transactions_v2_path, user_logs_path = (
    DATA_DIR / 'train.csv',
    DATA_DIR / 'train_v2.csv',
    DATA_DIR / 'members_v3.csv',
    DATA_DIR / 'transactions.csv',
    DATA_DIR / 'transactions_v2.csv',
    DATA_DIR / 'user_logs.csv',
)

coverage_query = '''
    WITH unique_users_by_cohort AS (
    SELECT
        DISTINCT msno AS unique_users
    FROM read_csv(?)
    WHERE msno IS NOT NULL
    ),
    
    users_quantity AS (
    SELECT 
        COUNT(unique_users) AS target_users
    FROM unique_users_by_cohort
    ),

    train_profiles AS (
    SELECT
        COUNT(*) AS users_with_profile
    FROM unique_users_by_cohort u
    WHERE EXISTS (
        SELECT 1
        FROM read_csv(?) m
        WHERE u.unique_users = m.msno
        )
    ),
    
    train_transactions AS (
    SELECT
        COUNT(*) AS users_with_transactions
    FROM unique_users_by_cohort u
    WHERE EXISTS (
        SELECT 1
        FROM read_csv(?) t
        WHERE u.unique_users = t.msno
        ) 
        OR EXISTS (
        SELECT 1
        FROM read_csv(?) t_v2
        WHERE u.unique_users = t_v2.msno
        )
    )
    
    SELECT
        (SELECT target_users FROM users_quantity) AS target_users,
        (SELECT users_with_profile FROM train_profiles) AS users_with_profile,
        (SELECT users_with_profile FROM train_profiles) / (SELECT target_users FROM users_quantity) * 100 AS profile_coverage_pct,
        (SELECT users_with_transactions FROM train_transactions) AS users_with_transactions,
        (SELECT users_with_transactions FROM train_transactions) / (SELECT target_users FROM users_quantity) * 100 AS transaction_coverage_pct
'''

cohort_1_result = con.execute(coverage_query, [str(train_path), str(members_path), str(transactions_path), str(transactions_v2_path)]).fetchdf()
cohort_2_result = con.execute(coverage_query, [str(train_v2_path), str(members_path), str(transactions_path), str(transactions_v2_path)]).fetchdf()

print('Покрытие профилями и транзакциями train.csv')
print(cohort_1_result.to_string(index=False))
print()
print('Покрытие профилями и транзакциями train_v2.csv')
print(cohort_2_result.to_string(index=False))
print()

# PART B. TEMPORAL DESIGN VALIDATION

# Проверяем наличие транзакционной истории и логов активности
# у пользователей целевых когорт до установленных дат среза.
# Покрытие рассчитывается по уникальным пользователям.
# Результат характеризует исторические записи по датам событий,
# но не доказывает их фактическую доступность на момент прогноза.

feature_query = '''
    WITH unique_users_by_cohort AS (
    SELECT
        DISTINCT msno AS unique_users
    FROM read_csv(?)
    WHERE msno IS NOT NULL
    ),
    
    users_quantity AS (
    SELECT 
        COUNT(unique_users) AS target_users
    FROM unique_users_by_cohort
    ),
    
    train_transactions AS (
    SELECT
        COUNT(*) AS users_with_prior_transactions
    FROM unique_users_by_cohort u
    WHERE EXISTS (
        SELECT 1
        FROM read_csv(?) t
        WHERE u.unique_users = t.msno
        AND transaction_date <= ?
        ) 
        OR EXISTS (
        SELECT 1
        FROM read_csv(?) t_v2
        WHERE u.unique_users = t_v2.msno
        AND transaction_date <= ?
        )
    ),
    
    train_logs AS (
        SELECT
        COUNT(*) AS users_with_prior_logs
    FROM unique_users_by_cohort u
    WHERE EXISTS (
        SELECT 1
        FROM read_csv(?) l
        WHERE u.unique_users = l.msno
        AND date <= ?
        ) 
    )
    
    SELECT 
        (SELECT target_users FROM users_quantity) AS target_users,
        (SELECT users_with_prior_transactions FROM train_transactions) AS users_with_prior_transactions,
        (SELECT users_with_prior_transactions FROM train_transactions) / (SELECT target_users FROM users_quantity) * 100 AS prior_transactions_covarage_pct,
        (SELECT users_with_prior_logs FROM train_logs) AS users_with_prior_logs,
        (SELECT users_with_prior_logs FROM train_logs) / (SELECT target_users FROM users_quantity) * 100 AS prior_logs_coverage_pct
'''

cutoff_date_jan = 20170131
cutoff_date_feb = 20170228

feature_result = con.execute(feature_query, [str(train_path), str(transactions_path), cutoff_date_jan, str(transactions_v2_path), cutoff_date_jan, str(user_logs_path), cutoff_date_jan]).fetchdf()
feature_result_v2 = con.execute(feature_query, [str(train_v2_path), str(transactions_path), cutoff_date_feb, str(transactions_v2_path), cutoff_date_feb, str(user_logs_path), cutoff_date_feb]).fetchdf()

print('Аудит признаков train.csv')
print(feature_result.to_string(index=False))
print()
print('Аудит признаков train_v2.csv')
print(feature_result_v2.to_string(index=False))
print()
