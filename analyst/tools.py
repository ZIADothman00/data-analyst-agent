"""Step 3: the tools the model may call, and the code that runs them."""

from __future__ import annotations

import datetime
import json
import math
from dataclasses import dataclass
from decimal import Decimal

import pandas as pd
import plotly.graph_objects as go

from .charts import MAX_SERIES, build_chart
from .data import Database, DataError, QueryResult

MAX_ROWS_FOR_MODEL = 100
MAX_ROWS_FOR_CHART = 2000
MAX_CELL_CHARS = 300

TOOLS = [
    {
        "name": "run_sql",
        "description": (
            "Run one read-only DuckDB SELECT on the user's tables and get the rows back. "
            "Use it for every number you report. Aggregate in SQL: at most "
            f"{MAX_ROWS_FOR_MODEL} rows are returned. Put table and column names in double quotes."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "purpose": {
                    "type": "string",
                    "description": "One short line, in the user's language, on what this checks.",
                },
                "sql": {"type": "string"},
            },
            "required": ["purpose", "sql"],
            "additionalProperties": False,
        },
    },
    {
        "name": "create_chart",
        "description": (
            "Show the user a chart built from a SQL query. Use bar to compare categories, line for "
            "change over time, scatter for the relation between two numbers. Sort in SQL. "
            f"Series limits: {MAX_SERIES}."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": list(MAX_SERIES)},
                "title": {"type": "string", "description": "In the user's language."},
                "sql": {"type": "string"},
                "x": {"type": "string", "description": "Result column for the x axis."},
                "y": {"type": "string", "description": "Numeric result column for the y axis."},
                "series": {
                    "type": "string",
                    "description": "Optional result column that splits the data into colours.",
                },
                "highlight": {
                    "type": "string",
                    "description": (
                        "Optional, bar charts without series only: the x value the answer is "
                        "about. That bar stands out and the others turn pale."
                    ),
                },
            },
            "required": ["kind", "title", "sql", "x", "y"],
            "additionalProperties": False,
        },
    },
]


@dataclass
class ToolOutput:
    content: str  # what the model reads
    is_error: bool = False
    figure: go.Figure | None = None  # what the user sees
    table: pd.DataFrame | None = None


def _plain(value):
    """Convert a database value to something JSON can hold."""
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, datetime.datetime) and value.time() == datetime.time():
        value = value.date()
    text = str(value)
    return text if len(text) <= MAX_CELL_CHARS else text[:MAX_CELL_CHARS] + "…"


def _to_json(result: QueryResult) -> str:
    return json.dumps(
        {
            "columns": result.columns,
            "rows": [[_plain(value) for value in row] for row in result.rows],
            "truncated": result.truncated,
        },
        ensure_ascii=False,
    )


def _check_arguments(name: str, arguments: object) -> dict:
    """Tool input is model output, so check it before using it."""
    schema = next((tool["input_schema"] for tool in TOOLS if tool["name"] == name), None)
    if schema is None:
        raise DataError(f'Unknown tool "{name}".')
    if not isinstance(arguments, dict):
        raise DataError("Tool input must be an object.")
    missing = [key for key in schema["required"] if key not in arguments]
    unknown = [key for key in arguments if key not in schema["properties"]]
    not_text = [key for key, value in arguments.items() if not isinstance(value, str)]
    if missing or unknown or not_text:
        raise DataError(f"Bad input. Missing: {missing}. Unknown: {unknown}. Not text: {not_text}.")
    return arguments


def run_tool(database: Database, name: str, arguments: object) -> ToolOutput:
    """Run a tool. Errors go back to the model as text so that it can correct itself."""
    try:
        args = _check_arguments(name, arguments)
        if name == "run_sql":
            result = database.query(args["sql"], limit=MAX_ROWS_FOR_MODEL)
            return ToolOutput(_to_json(result), table=result.frame())

        result = database.query(args["sql"], limit=MAX_ROWS_FOR_CHART)
        if result.truncated:
            raise DataError(f"More than {MAX_ROWS_FOR_CHART} rows. Aggregate in SQL first.")
        frame = result.frame()
        figure = build_chart(
            frame,
            args["kind"],
            args["title"],
            args["x"],
            args["y"],
            series=args.get("series") or None,
            highlight=args.get("highlight") or None,
        )
        return ToolOutput(f"Chart shown to the user ({len(frame)} rows).", False, figure, frame)
    except DataError as error:
        return ToolOutput(str(error), is_error=True)
