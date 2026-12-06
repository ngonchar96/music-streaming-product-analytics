CREATE OR REPLACE VIEW stg_user_logs AS

    SELECT
        msno,
        date AS activity_date_raw,
        CAST(TRY_STRPTIME(date, '%Y%m%d') AS DATE) AS activity_date,
        num_25,
        num_50,
        num_75,
        num_985,
        num_100,
        num_unq,
        total_secs,
        'user_logs' AS source_file
    FROM read_csv(
        $user_logs_path,
        header = true,
        columns = {
            'msno': 'VARCHAR',
            'date': 'VARCHAR',
            'num_25': 'BIGINT',
            'num_50': 'BIGINT',
            'num_75': 'BIGINT',
            'num_985': 'BIGINT',
            'num_100': 'BIGINT',
            'num_unq': 'BIGINT',
            'total_secs': 'DOUBLE'
        }
    )

    UNION ALL

    SELECT
        msno,
        date AS activity_date_raw,
        CAST(TRY_STRPTIME(date, '%Y%m%d') AS DATE) AS activity_date,
        num_25,
        num_50,
        num_75,
        num_985,
        num_100,
        num_unq,
        total_secs,
        'user_logs_v2' AS source_file
    FROM read_csv(
        $user_logs_v2_path,
        header = true,
        columns = {
            'msno': 'VARCHAR',
            'date': 'VARCHAR',
            'num_25': 'BIGINT',
            'num_50': 'BIGINT',
            'num_75': 'BIGINT',
            'num_985': 'BIGINT',
            'num_100': 'BIGINT',
            'num_unq': 'BIGINT',
            'total_secs': 'DOUBLE'
        }
    );


CREATE OR REPLACE VIEW stg_transactions AS

    SELECT
        msno,
        payment_method_id,
        payment_plan_days,
        plan_list_price,
        actual_amount_paid,
        is_auto_renew,
        transaction_date AS transaction_date_raw,
        CAST(TRY_STRPTIME(transaction_date, '%Y%m%d') AS DATE) AS transaction_date,
        membership_expire_date AS membership_expire_date_raw,
        CAST(TRY_STRPTIME(membership_expire_date, '%Y%m%d') AS DATE) AS membership_expire_date,
        is_cancel,
        'transactions' AS source_file
    FROM read_csv(
        $transactions_path,
        header = true,
        columns = {
            'msno': 'VARCHAR',
            'payment_method_id': 'BIGINT',
            'payment_plan_days': 'BIGINT',
            'plan_list_price': 'BIGINT',
            'actual_amount_paid': 'BIGINT',
            'is_auto_renew': 'BIGINT',
            'transaction_date': 'VARCHAR',
            'membership_expire_date': 'VARCHAR',
            'is_cancel': 'BIGINT'
        }
    )

    UNION ALL

    SELECT
        msno,
        payment_method_id,
        payment_plan_days,
        plan_list_price,
        actual_amount_paid,
        is_auto_renew,
        transaction_date AS transaction_date_raw,
        CAST(TRY_STRPTIME(transaction_date, '%Y%m%d') AS DATE) AS transaction_date,
        membership_expire_date AS membership_expire_date_raw,
        CAST(TRY_STRPTIME(membership_expire_date, '%Y%m%d') AS DATE) AS membership_expire_date,
        is_cancel,
        'transactions_v2' AS source_file
    FROM read_csv(
        $transactions_v2_path,
        header = true,
        columns = {
            'msno': 'VARCHAR',
            'payment_method_id': 'BIGINT',
            'payment_plan_days': 'BIGINT',
            'plan_list_price': 'BIGINT',
            'actual_amount_paid': 'BIGINT',
            'is_auto_renew': 'BIGINT',
            'transaction_date': 'VARCHAR',
            'membership_expire_date': 'VARCHAR',
            'is_cancel': 'BIGINT'
        }
    );

    CREATE OR REPLACE VIEW stg_members AS

    SELECT
        msno,
        city,
        bd,
        gender,
        registered_via,
        registration_init_time AS registration_init_date_raw,
        CAST(TRY_STRPTIME(registration_init_time, '%Y%m%d') AS DATE) AS registration_init_date,
        'members_v3' AS source_file
    FROM read_csv(
        $members_v3_path,
        header = true,
        columns = {
            'msno': 'VARCHAR',
            'city': 'BIGINT',
            'bd': 'BIGINT',
            'gender': 'VARCHAR',
            'registered_via': 'BIGINT',
            'registration_init_time': 'VARCHAR'
        }

    );

CREATE OR REPLACE VIEW stg_churn_cohorts AS

    SELECT
        msno,
        is_churn,
        'train' AS source_file
    FROM read_csv(
        $train_path,
        header = true,
        columns = {
        'msno': 'VARCHAR',
        'is_churn': 'BIGINT'
        }
    )

    UNION ALL

    SELECT
        msno,
        is_churn,
        'train_v2' AS source_file
    FROM read_csv(
        $train_v2_path,
        header = true,
        columns = {
            'msno': 'VARCHAR',
            'is_churn': 'BIGINT'
        }
    );