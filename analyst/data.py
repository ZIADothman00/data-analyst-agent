"""Step 1: turn a spreadsheet into a locked-down, in-memory SQL database.

The model writes SQL, and we run it. That is only acceptable because of the limits here:
the database has no access to files or the network, only a single SELECT is allowed,
and every query has a time limit.
"""

from __future__ import annotations

import io
import re
import threading
from dataclasses import dataclass
from pathlib import Path

import duckdb
import pandas as pd

QUERY_TIMEOUT_SECONDS = 15
HEADER_SCAN_ROWS = 15


class DataError(Exception):
    """A problem with the file or the query. The message is safe to show to the model."""


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[tuple]
    truncated: bool

    def frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.rows, columns=self.columns)


def _find_header_row(preview: pd.DataFrame) -> int:
    """Real spreadsheets often start with a title. The header is the first 'full' row."""
    filled = preview.notna().sum(axis=1)
    if filled.empty:
        return 0
    return int((filled >= max(1, filled.max() * 0.6)).idxmax())


def _unique(names: list[str]) -> list[str]:
    """Make names unique. SQL ignores case, so 'Name' and 'name' would collide."""
    taken: set[str] = set()
    result = []
    for name in names:
        candidate, n = name, 2
        while candidate.lower() in taken:
            candidate, n = f"{name}_{n}", n + 1
        taken.add(candidate.lower())
        result.append(candidate)
    return result


def _clean(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.dropna(how="all").dropna(axis=1, how="all").reset_index(drop=True)
    names = []
    for position, column in enumerate(frame.columns, start=1):
        name = re.sub(r"\s+", " ", str(column)).strip()
        names.append(f"column_{position}" if not name or name.startswith("Unnamed:") else name)
    frame.columns = _unique(names)

    # A database column has one type, but an Excel column can mix numbers, dates and text.
    for column in frame.columns:
        if frame[column].dtype != object:
            continue
        kind = pd.api.types.infer_dtype(frame[column], skipna=True)
        if kind in {"date", "datetime"}:
            frame[column] = pd.to_datetime(frame[column], errors="coerce")
        elif kind in {"integer", "floating", "mixed-integer-float", "decimal"}:
            frame[column] = pd.to_numeric(frame[column])
        elif kind not in {"string", "boolean"}:
            frame[column] = frame[column].map(lambda v: None if pd.isna(v) else str(v))
    return frame


def read_tables(content: bytes, filename: str) -> dict[str, pd.DataFrame]:
    """Read every sheet of a workbook (or a single CSV) into clean tables."""
    suffix = Path(filename).suffix.lower()
    sheets: dict[str, pd.DataFrame] = {}
    try:
        if suffix == ".csv":
            try:
                text = content.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = content.decode("cp1256")  # Arabic Windows
            sheets[Path(filename).stem] = pd.read_csv(io.StringIO(text))
        elif suffix == ".xlsx":
            with pd.ExcelFile(io.BytesIO(content), engine="openpyxl") as book:
                for sheet in book.sheet_names:
                    preview = pd.read_excel(
                        book, sheet_name=sheet, header=None, nrows=HEADER_SCAN_ROWS
                    )
                    header = _find_header_row(preview)
                    sheets[str(sheet)] = pd.read_excel(book, sheet_name=sheet, header=header)
        else:
            raise DataError("Unsupported file type. Use .xlsx or .csv.")
    except DataError:
        raise
    except Exception as error:  # parsers raise many unrelated types on damaged files
        raise DataError(f"Could not read the file: {error}") from error

    cleaned = [(name, _clean(frame)) for name, frame in sheets.items()]
    cleaned = [(name, frame) for name, frame in cleaned if not frame.empty]
    if not cleaned:
        raise DataError("The file has no data.")

    names = _unique([re.sub(r"\W+", "_", name).strip("_") or "table" for name, _ in cleaned])
    return {name: frame for name, (_, frame) in zip(names, cleaned, strict=True)}


class Database:
    """Read-only SQL over the uploaded tables."""

    def __init__(self, tables: dict[str, pd.DataFrame], timeout: float = QUERY_TIMEOUT_SECONDS):
        self.tables = tables
        self.timeout = timeout
        self._connection = duckdb.connect(":memory:")
        for name, frame in tables.items():
            self._connection.register("incoming", frame)
            self._connection.execute(f'CREATE TABLE "{name}" AS SELECT * FROM incoming')
            self._connection.unregister("incoming")

        # From here on: no files, no network, no reading Python variables, no undoing this.
        self._connection.execute("SET enable_external_access = false")
        self._connection.execute("SET python_enable_replacements = false")
        self._connection.execute("SET memory_limit = '1GB'")
        self._connection.execute("SET lock_configuration = true")

    def query(self, sql: str, limit: int) -> QueryResult:
        try:
            statements = self._connection.extract_statements(sql)
        except duckdb.Error as error:
            raise DataError(f"SQL error: {error}") from error
        if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
            raise DataError("Only one SELECT statement is allowed per call.")

        timer = threading.Timer(self.timeout, self._connection.interrupt)
        timer.start()
        try:
            cursor = self._connection.execute(statements[0])
            columns = [column[0] for column in cursor.description]
            rows = cursor.fetchmany(limit + 1)
        except duckdb.InterruptException as error:
            raise DataError(f"Query stopped after {self.timeout} seconds.") from error
        except duckdb.Error as error:
            raise DataError(f"SQL error: {error}") from error
        finally:
            timer.cancel()
        return QueryResult(columns, rows[:limit], truncated=len(rows) > limit)

    def describe(self, sample_rows: int = 3) -> str:
        """The text that tells the model what data exists."""
        parts = []
        for name, frame in self.tables.items():
            info = self.query(f'DESCRIBE "{name}"', limit=1000)
            columns = "\n".join(f'  - "{row[0]}" ({row[1]})' for row in info.rows)
            sample = frame.head(sample_rows).to_csv(index=False).strip()
            parts.append(
                f'Table "{name}": {len(frame)} rows\n{columns}\nFirst rows as CSV:\n{sample}'
            )
        return "\n\n".join(parts)
