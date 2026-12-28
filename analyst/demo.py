"""Free demo mode: a scripted stand-in for the Claude client.

There is no AI here. Three known questions have a pre-written plan of tool calls.
The tool calls are real, though: they run on the sample file through the same agent loop,
and the numbers in the answers are read from their results. The tests use this too.
"""

from __future__ import annotations

import difflib
import json
from types import SimpleNamespace


def _sql(purpose: str, sql: str) -> tuple[str, dict]:
    return "run_sql", {"purpose": purpose, "sql": sql}


def _march(results: list[list[list]]) -> str:
    totals, changes, stock = results[0], results[1], results[2]
    february, march = totals[0][1], totals[1][1]
    branch, product, change = changes[0]
    drop = february - march
    return (
        f"**Revenue fell {drop / february:.0%} in March**, from EGP {february:,.0f} "
        f"to EGP {march:,.0f}.\n\n"
        f"- The biggest drop was **{product} sales in {branch}**: EGP {-change:,.0f} less "
        "than February.\n"
        f"- The Inventory sheet shows {product} was **out of stock there for {stock[0][0]} days** "
        "in March.\n\n"
        "The stock-out is the most likely cause: the month, branch and product all match. "
        "The data does not show why the stock ran out."
    )


def _top(results: list[list[list]]) -> str:
    rows = results[0]
    total = sum(row[1] for row in rows)
    lines = "\n".join(f"{i}. {name}: EGP {value:,.0f}" for i, (name, value) in enumerate(rows, 1))
    return (
        f"**{rows[0][0]} brings in the most revenue**, "
        f"{rows[0][1] / total:.0%} of the total.\n\n{lines}"
    )


def _branches(results: list[list[list]]) -> str:
    rows = results[0]
    first, last = rows[0], rows[-1]
    return (
        f"**{first[0]} leads** with EGP {first[1]:,.0f} for the year. "
        f"{last[0]} is lowest with EGP {last[1]:,.0f}.\n\n"
        "The chart shows each branch month by month."
    )


SCRIPTS = {
    "Why did sales drop in March?": (
        [
            _sql(
                "Check that sales really dropped",
                """SELECT month("Date") AS "Month", sum("Revenue") AS "Revenue"
FROM "Sales"
WHERE month("Date") IN (2, 3)
GROUP BY 1
ORDER BY 1""",
            ),
            _sql(
                "Find the branch and product behind the drop",
                """SELECT "Branch", "Product",
       sum(CASE WHEN month("Date") = 3 THEN "Revenue" ELSE -"Revenue" END) AS "Change"
FROM "Sales"
WHERE month("Date") IN (2, 3)
GROUP BY 1, 2
ORDER BY 3
LIMIT 5""",
            ),
            _sql(
                "Look for a cause in the inventory",
                """SELECT "Days Out of Stock"
FROM "Inventory"
WHERE "Month" = 3 AND "Branch" = 'Alexandria' AND "Product" = 'Laptop'""",
            ),
            (
                "create_chart",
                {
                    "kind": "bar",
                    "title": "Monthly revenue",
                    "sql": """SELECT strftime("Date", '%b') AS "Month",
       sum("Revenue") AS "Revenue (EGP)"
FROM "Sales"
GROUP BY 1
ORDER BY min("Date")""",
                    "x": "Month",
                    "y": "Revenue (EGP)",
                    "highlight": "Mar",
                },
            ),
        ],
        _march,
    ),
    "Which products bring in the most revenue?": (
        [
            _sql(
                "Rank products by revenue",
                """SELECT "Product", sum("Revenue") AS "Revenue"
FROM "Sales"
GROUP BY 1
ORDER BY 2 DESC""",
            ),
            (
                "create_chart",
                {
                    "kind": "bar",
                    "title": "Revenue by product",
                    "sql": """SELECT "Product", sum("Revenue") AS "Revenue (EGP)"
FROM "Sales"
GROUP BY 1
ORDER BY 2 DESC""",
                    "x": "Product",
                    "y": "Revenue (EGP)",
                },
            ),
        ],
        _top,
    ),
    "How do the branches compare?": (
        [
            _sql(
                "Add up revenue per branch",
                """SELECT "Branch", sum("Revenue") AS "Revenue"
FROM "Sales"
GROUP BY 1
ORDER BY 2 DESC""",
            ),
            (
                "create_chart",
                {
                    "kind": "line",
                    "title": "Monthly revenue by branch",
                    "sql": """SELECT strftime("Date", '%b') AS "Month", "Branch",
       sum("Revenue") AS "Revenue (EGP)"
FROM "Sales"
GROUP BY 1, 2
ORDER BY min("Date"), 2""",
                    "x": "Month",
                    "y": "Revenue (EGP)",
                    "series": "Branch",
                },
            ),
        ],
        _branches,
    ),
}


def match_question(text: str) -> tuple[str | None, str | None]:
    """Return (known question, None), or (None, the closest one) when the text differs.

    A close match is only suggested, never answered: "drop in May" looks almost the same as
    "drop in March" but needs a different answer.
    """
    known = {question.lower().rstrip("?"): question for question in SCRIPTS}
    typed = " ".join(text.lower().split()).rstrip("?؟!. ")
    if typed in known:
        return known[typed], None
    close = difflib.get_close_matches(typed, known, n=1, cutoff=0.7)
    return None, known[close[0]] if close else None


class DemoClient:
    """Has the one method the agent uses: client.beta.messages.create(...)."""

    def __init__(self):
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, *, messages: list, **_ignored):
        start = max(i for i, m in enumerate(messages) if isinstance(m["content"], str))
        question, closest = match_question(messages[start]["content"])
        if question is None:
            hint = f"Did you mean **{closest}**\n\n" if closest else ""
            return _reply(
                text=f"{hint}This demo has no AI, so it only answers the suggested questions. "
                "Click one below, or switch to **Claude API** in the sidebar to ask anything."
            )

        plan, write_answer = SCRIPTS[question]
        outputs = [
            block["content"]
            for message in messages[start + 1 :]
            if message["role"] == "user"
            for block in message["content"]
        ]
        if len(outputs) < len(plan):
            return _reply(tool=plan[len(outputs)], tool_id=f"demo_{len(messages)}")
        rows = [json.loads(o)["rows"] for o in outputs if o.startswith("{")]
        return _reply(text=write_answer(rows))


def _reply(text: str = "", tool: tuple[str, dict] | None = None, tool_id: str = ""):
    if tool:
        block = SimpleNamespace(type="tool_use", id=tool_id, name=tool[0], input=tool[1])
    else:
        block = SimpleNamespace(type="text", text=text)
    usage = SimpleNamespace(
        input_tokens=0, output_tokens=0, cache_read_input_tokens=0, cache_creation_input_tokens=0
    )
    return SimpleNamespace(
        content=[block], stop_reason="tool_use" if tool else "end_turn", usage=usage
    )
