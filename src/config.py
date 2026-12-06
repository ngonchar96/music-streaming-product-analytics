from pathlib import Path

# Определяем корневую директорию проекта.
# Это позволяет обращаться к данным независимо от рабочей директории запуска.
# Формируем путь к папке с исходными CSV-файлами.

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data" / "raw"

PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
LEGACY_DB_PATH = PROCESSED_DIR / 'analytics.duckdb'

SQL_DIR = PROJECT_ROOT / "sql"

ANALYTICS_DB_PATH = PROCESSED_DIR / 'kkbox_analytics.duckdb'
