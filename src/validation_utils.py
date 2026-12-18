from pathlib import Path

import duckdb


def resolve_path(path: Path) -> Path:
    resolved_path = path.resolve()

    if not resolved_path.is_file():
        raise FileNotFoundError(
            f'Не найден файл базы DuckDB: {resolved_path}'
        )

    return resolved_path


def validate_required_relation(
    connection: duckdb.DuckDBPyConnection,
    relation_name: str,
    expected_relation_type: str,
) -> None:
    result = connection.execute(
        '''
        SELECT table_type
        FROM information_schema.tables
        WHERE table_schema = 'main' AND table_name = ?
        LIMIT 1
        ''',
        [relation_name],
    ).fetchone()

    if result is None:
        raise RuntimeError(
            f'В базе DuckDB отсутствует обязательный объект: {relation_name}'
        )

    actual_type = result[0]
    if actual_type != expected_relation_type:
        raise RuntimeError(
            f'{relation_name} имеет тип {actual_type}, '
            f'ожидался {expected_relation_type}.'
        )


def raise_gate_violations(
    gate_name: str,
    violations: list[str],
) -> None:
    if violations:
        raise RuntimeError(
            f'{gate_name} gate не пройден:\n'
            + '\n'.join(
                f'- {violation}'
                for violation in violations
            )
        )
