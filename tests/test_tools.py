import json

import pandas as pd
import pytest

from analyst.data import Database
from analyst.tools import run_tool


@pytest.fixture
def database():
    return Database(
        {
            "t": pd.DataFrame(
                {
                    "g": [f"g{i}" for i in range(9)],
                    "v": range(9),
                    "d": pd.date_range("2025-01-01", periods=9),
                }
            )
        }
    )


def chart(database, **changes):
    arguments = {"kind": "bar", "title": "T", "sql": "SELECT * FROM t", "x": "g", "y": "v"}
    return run_tool(database, "create_chart", arguments | changes)


def test_sql_result_is_valid_json(database):
    sql = "SELECT d, 1.5::DECIMAL(4,2) AS n, 'nan'::DOUBLE AS bad FROM t LIMIT 1"
    output = run_tool(database, "run_sql", {"purpose": "p", "sql": sql})
    assert json.loads(output.content)["rows"] == [["2025-01-01", 1.5, None]]


def test_chart_values_come_from_the_database(database):
    output = chart(database)
    assert not output.is_error
    assert list(output.figure.data[0].y) == list(range(9))


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"x": "missing"}, "must appear once"),
        ({"y": "g"}, "not numeric"),
        ({"series": "g"}, "too many"),
        ({"highlight": "nope"}, "not a value"),
        ({"highlight": "g1", "kind": "line"}, "only works on a bar"),
        ({"kind": "pie"}, "kind must be"),
        ({"sql": "SELECT * FROM t WHERE v > 99"}, "no rows"),
        ({"sql": "SELECT nope FROM t"}, "SQL error"),
        ({"extra": "x"}, "Unknown"),
        ({"title": 5}, "Not text"),
    ],
)
def test_chart_mistakes_go_back_to_the_model(database, changes, message):
    output = chart(database, **changes)
    assert output.is_error and message in output.content and output.figure is None


def test_highlight_makes_one_bar_stand_out(database):
    colours = chart(database, highlight="g1").figure.data[0].marker.color
    assert colours[1] != colours[0] and len(set(colours)) == 2


def test_unknown_tool(database):
    assert run_tool(database, "delete_everything", {}).is_error
