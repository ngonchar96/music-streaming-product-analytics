import argparse
from pathlib import Path

import duckdb

from config import ANALYTICS_DB_PATH, DATA_DIR


VIEW_SOURCE_CONTRACTS: dict[str, dict[str, Path]] = {
    "stg_members": {
        "members_v3": DATA_DIR / "members_v3.csv",
    },
    "stg_transactions": {
        "transactions": DATA_DIR / "transactions.csv",
        "transactions_v2": DATA_DIR / "transactions_v2.csv",
    },
    "stg_churn_cohorts": {
        "train": DATA_DIR / "train.csv",
        "train_v2": DATA_DIR / "train_v2.csv",
    },
    "stg_user_logs": {
        "user_logs": DATA_DIR / "user_logs.csv",
        "user_logs_v2": DATA_DIR / "user_logs_v2.csv",
    },
}

USER_LOGS_VIEW = "stg_user_logs"


def parse_args(
    argv: list[str] | None = None,
) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Read-only reconciliation исходных CSV "
            'и staging view в аналитической базе DuckDB.'
        )
    )
    parser.add_argument(
        "--include-user-logs",
        action="store_true",
        help=(
            "Включить тяжёлую сверку stg_user_logs. "
            "Флаг требует отдельного разрешения на полный scan."
        ),
    )
    return parser.parse_args(argv)


def validate_inputs(
    database_path: Path,
    contracts: dict[str, dict[str, Path]],
) -> None:
    required_files = [database_path]
    required_files.extend(
        raw_path
        for sources in contracts.values()
        for raw_path in sources.values()
    )

    missing_files = [
        path
        for path in required_files
        if not path.is_file()
    ]

    if missing_files:
        formatted_paths = "\n".join(
            f"- {path}"
            for path in missing_files
        )
        raise FileNotFoundError(
            "Не найдены обязательные файлы:\n"
            f"{formatted_paths}"
        )


def fetch_raw_row_count(
    connection: duckdb.DuckDBPyConnection,
    raw_path: Path,
) -> int:
    result = connection.execute(
        """
        SELECT COUNT(*)
        FROM read_csv(
            ?,
            header = true,
            all_varchar = true
        )
        """,
        [str(raw_path.resolve())],
    ).fetchone()

    if result is None:
        raise RuntimeError(
            f"DuckDB не вернул raw row count для {raw_path}."
        )

    return result[0]


def fetch_staging_source_counts(
    connection: duckdb.DuckDBPyConnection,
    view_name: str,
) -> dict[str, int]:
    if view_name not in VIEW_SOURCE_CONTRACTS:
        raise ValueError(
            f"Неизвестный staging view: {view_name}."
        )

    rows = connection.execute(
        f"""
        SELECT
            source_file,
            COUNT(*) AS row_count
        FROM {view_name}
        GROUP BY source_file
        ORDER BY source_file
        """
    ).fetchall()

    return {
        source_file: row_count
        for source_file, row_count in rows
    }


def reconcile_view(
    connection: duckdb.DuckDBPyConnection,
    view_name: str,
    source_contract: dict[str, Path],
) -> list[tuple[str, str, int, int, int]]:
    staging_counts = fetch_staging_source_counts(
        connection,
        view_name,
    )

    expected_sources = set(source_contract)
    actual_sources = set(staging_counts)

    if actual_sources != expected_sources:
        missing_sources = sorted(
            expected_sources - actual_sources
        )
        unexpected_sources = sorted(
            actual_sources - expected_sources
        )
        raise ValueError(
            f"Нарушен source contract для {view_name}. "
            f"Отсутствуют: {missing_sources}; "
            f"неожиданные: {unexpected_sources}."
        )

    results = []

    for source_file, raw_path in source_contract.items():
        raw_count = fetch_raw_row_count(
            connection,
            raw_path,
        )
        staging_count = staging_counts[source_file]
        difference = staging_count - raw_count

        results.append(
            (
                view_name,
                source_file,
                raw_count,
                staging_count,
                difference,
            )
        )

    return results


def print_results(
    results: list[tuple[str, str, int, int, int]],
) -> None:
    print(
        "view_name | source_file | raw_rows | "
        "staging_rows | difference"
    )

    for (
        view_name,
        source_file,
        raw_count,
        staging_count,
        difference,
    ) in results:
        print(
            f"{view_name} | {source_file} | {raw_count} | "
            f"{staging_count} | {difference}"
        )


def main() -> None:
    args = parse_args()

    selected_contracts = {
        view_name: source_contract
        for view_name, source_contract
        in VIEW_SOURCE_CONTRACTS.items()
        if args.include_user_logs
        or view_name != USER_LOGS_VIEW
    }

    validate_inputs(
        ANALYTICS_DB_PATH,
        selected_contracts,
    )

    connection = duckdb.connect(
        str(ANALYTICS_DB_PATH),
        read_only=True,
    )

    try:
        results = []

        for view_name, source_contract in (
            selected_contracts.items()
        ):
            results.extend(
                reconcile_view(
                    connection,
                    view_name,
                    source_contract,
                )
            )

        print_results(results)

        mismatches = [
            result
            for result in results
            if result[4] != 0
        ]

        if mismatches:
            raise ValueError(
                "Reconciliation не пройдена: "
                f"обнаружено несовпадений — {len(mismatches)}."
            )
    finally:
        connection.close()


if __name__ == "__main__":
    main()
