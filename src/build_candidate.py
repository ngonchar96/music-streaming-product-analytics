import argparse
from pathlib import Path

import duckdb

from config import DATA_DIR, LEGACY_DB_PATH, SQL_DIR


STAGING_SQL_PATH = SQL_DIR / '01_staging.sql'
AGGREGATES_SQL_PATH = SQL_DIR / '02_aggregates.sql'
MARTS_SQL_PATH = SQL_DIR / '03_marts.sql'
PRODUCT_ANALYTICS_SQL_PATH = SQL_DIR / '04_product_analytics.sql'
DEFAULT_BUILD_THREADS = 4


SOURCE_PATHS: dict[str, Path] = {
    '$user_logs_path': DATA_DIR / 'user_logs.csv',
    '$user_logs_v2_path': DATA_DIR / 'user_logs_v2.csv',
    '$transactions_path': DATA_DIR / 'transactions.csv',
    '$transactions_v2_path': DATA_DIR / 'transactions_v2.csv',
    '$members_v3_path': DATA_DIR / 'members_v3.csv',
    '$train_path': DATA_DIR / 'train.csv',
    '$train_v2_path': DATA_DIR / 'train_v2.csv',
}


def parse_args(
    argv: list[str] | None = None,
) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            'Подготовка staging SQL, aggregates SQL, marts SQL и product_analytics SQL для сборки '
            'аналитической базы DuckDB.'
        )
    )

    parser.add_argument(
        '--output-db',
        type=Path,
        required=True,
        help='Путь к выходному файлу DuckDB.',
    )

    parser.add_argument(
        '--threads',
        type=int,
        default=DEFAULT_BUILD_THREADS,
        help='Число потоков DuckDB при сборке (по умолчанию %(default)s).'
    )

    args = parser.parse_args(argv)

    if args.threads < 1:
        parser.error('--threads должен быть не меньше 1.')

    return args


def validate_required_files(
    sql_paths: list[Path],
    source_paths: dict[str, Path],
) -> None:
    required_files = sql_paths.copy()
    required_files.extend(source_paths.values())

    missing_files = [
        path
        for path in required_files
        if not path.is_file()
    ]

    if missing_files:
        formatted_paths = '\n'.join(
            f'- {path}'
            for path in missing_files
        )

        raise FileNotFoundError(
            'Не найдены обязательные файлы:\n'
            f'{formatted_paths}'
        )


def sql_quote_path(path: Path) -> str:
    absolute_path = str(path.resolve())
    escaped_path = absolute_path.replace("'", "''")
    return f"'{escaped_path}'"


def render_staging_sql(
    staging_path: Path,
    source_paths: dict[str, Path],
) -> str:
    sql_template = staging_path.read_text(encoding='utf-8')

    missing_placeholders = [
        placeholder
        for placeholder in source_paths
        if placeholder not in sql_template
    ]

    if missing_placeholders:
        formatted_placeholders = "\n".join(
            f'- {placeholder}'
            for placeholder in missing_placeholders
        )

        raise ValueError(
            'В SQL-шаблоне отсутствуют обязательные placeholders:\n'
            f'{formatted_placeholders}'
        )

    rendered_staging_sql = sql_template

    for placeholder, path in source_paths.items():
        quoted_path = sql_quote_path(path)
        rendered_staging_sql = rendered_staging_sql.replace(
            placeholder,
            quoted_path,
        )

    return rendered_staging_sql


def execute_build_sql(
    output_db_path: Path,
    sql_list: list[str],
    threads: int
) -> None:
    connection = duckdb.connect(str(output_db_path))

    try:
        connection.execute(f'SET threads = {threads}')

        connection.execute('SET preserve_insertion_order = false')
        connection.execute('BEGIN TRANSACTION')
        try:
            for sql in sql_list:
                connection.execute(sql)
        except Exception:
            connection.execute('ROLLBACK')
            raise
        else:
            connection.execute('COMMIT')
    finally:
        connection.close()


def main() -> None:
    args = parse_args()

    output_db_path = args.output_db.resolve()
    if output_db_path.is_relative_to(DATA_DIR.resolve()):
        raise ValueError('Выходная база должна находиться вне каталога исходных данных.')
    if LEGACY_DB_PATH.is_file() and (
        output_db_path == LEGACY_DB_PATH.resolve()
        or (output_db_path.is_file() and output_db_path.samefile(LEGACY_DB_PATH))
    ):
        raise ValueError('Укажи другой выходной файл. analytics.duckdb хранит старую сборку.')

    validate_required_files(
        [STAGING_SQL_PATH, AGGREGATES_SQL_PATH, MARTS_SQL_PATH, PRODUCT_ANALYTICS_SQL_PATH],
        SOURCE_PATHS,
    )

    rendered_staging_sql = render_staging_sql(
        STAGING_SQL_PATH,
        SOURCE_PATHS,
    )

    sql = [rendered_staging_sql]
    sql.extend([x.read_text(encoding='utf-8') for x in [AGGREGATES_SQL_PATH, MARTS_SQL_PATH, PRODUCT_ANALYTICS_SQL_PATH]])

    execute_build_sql(
        output_db_path,
        sql,
        args.threads
    )

    print(
        'Все SQL запросы успешно выполнены. '
        f'Целевая база: {output_db_path}.'
    )


if __name__ == '__main__':
    main()
