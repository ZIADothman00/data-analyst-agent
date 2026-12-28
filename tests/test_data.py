import io

import pandas as pd
import pytest

from analyst.data import Database, DataError, read_tables


def workbook(**sheets) -> bytes:
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for name, rows in sheets.items():
            pd.DataFrame(rows).to_excel(writer, sheet_name=name, index=False, header=False)
    return buffer.getvalue()


@pytest.fixture
def database():
    return Database({"t": pd.DataFrame({"a": [1, 2, 3]})})


def test_title_rows_above_the_header_are_skipped():
    content = workbook(s=[["تقرير المبيعات", None], [None, None], ["الفرع", "مبيعات"], ["أ", 5]])
    frame = read_tables(content, "x.xlsx")["s"]
    assert list(frame.columns) == ["الفرع", "مبيعات"]
    assert frame["مبيعات"].tolist() == [5]


def test_mixed_columns_and_duplicate_names_load_into_sql():
    content = workbook(s=[["Name", "name", "v"], ["x", "y", 1], ["z", "w", "n/a?"]])
    tables = read_tables(content, "x.xlsx")
    assert list(tables["s"].columns) == ["Name", "name_2", "v"]
    assert Database(tables).query("SELECT v FROM s", 10).rows == [("1",), ("n/a?",)]


def test_dates_become_real_dates():
    content = workbook(s=[["d", "v"], [pd.Timestamp("2025-03-01"), 1], [None, 2]])
    result = Database(read_tables(content, "x.xlsx")).query("SELECT month(d) FROM s", 10)
    assert result.rows == [(3,), (None,)]


def test_empty_sheets_are_ignored_and_names_are_cleaned():
    content = workbook(**{"empty": [], "مبيعات 2025": [["a"], [1]]})
    assert list(read_tables(content, "x.xlsx")) == ["مبيعات_2025"]


def test_arabic_windows_csv():
    frame = read_tables("الاسم,قيمة\nسارة,3\n".encode("cp1256"), "x.csv")["x"]
    assert frame["الاسم"].tolist() == ["سارة"]


@pytest.mark.parametrize("name, content", [("a.pdf", b"x"), ("a.xlsx", b"junk"), ("a.csv", b"")])
def test_bad_files_give_a_clear_error(name, content):
    with pytest.raises(DataError):
        read_tables(content, name)


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE t",
        "INSERT INTO t VALUES (9)",
        "SELECT 1; SELECT 2",
        "COPY t TO 'out.csv'",
        "SET lock_configuration = false",
        "ATTACH 'other.db'",
        "",
    ],
)
def test_only_a_single_select_runs(database, sql):
    with pytest.raises(DataError):
        database.query(sql, 10)
    assert database.query("SELECT count(*) FROM t", 1).rows == [(3,)]


def test_select_cannot_read_files_or_python_variables(database, tmp_path):
    secret = tmp_path / "secret.csv"
    secret.write_text("a\n1\n")
    path = secret.as_posix()
    hidden = pd.DataFrame({"a": [1]})  # noqa: F841
    for sql in (
        f"SELECT * FROM read_csv('{path}')",
        f"SELECT * FROM read_text('{path}')",
        f"SELECT * FROM '{path}'",
        "SELECT * FROM glob('*')",
        "SELECT * FROM read_csv('https://example.com/a.csv')",
        "SELECT * FROM hidden",
    ):
        with pytest.raises(DataError):
            database.query(sql, 10)


def test_long_queries_are_stopped():
    database = Database({"t": pd.DataFrame({"a": range(3000)})}, timeout=0.3)
    with pytest.raises(DataError, match="stopped"):
        database.query("SELECT sum(sin(x.a*y.a*z.a)) FROM t x, t y, t z", 10)
    assert database.query("SELECT 1", 1).rows == [(1,)]


def test_row_limit_reports_truncation(database):
    assert database.query("SELECT * FROM t", 2).truncated
    assert not database.query("SELECT * FROM t", 3).truncated
