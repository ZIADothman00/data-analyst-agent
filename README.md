# Data Analyst Agent

[![CI](https://github.com/ZIADothman00/data-analyst-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/ZIADothman00/data-analyst-agent/actions/workflows/ci.yml)

An AI agent that answers questions about Excel files. Upload a spreadsheet, ask
"Why did sales drop in March?", and get an explanation, a chart, and the SQL behind every step.

The agent loop is written by hand, without a framework, so you can read exactly how it works.

![An answer with its chart](docs/screenshot.jpg)

## Features

- **Explains, not just charts.** For a "why" question the agent checks the claim, breaks the change
  down, and looks for a cause in the other sheets.
- **Shows its work.** Open "How I got this" under any answer to see each query and its result.
- **Charts that make the point.** Bar, line and scatter charts, with the bar the answer is about
  highlighted. The data behind each chart can be downloaded.
- **Handles real spreadsheets.** Title rows above the table, several sheets, mixed column types,
  and Arabic CSV files.
- **Follow-up questions.** The agent remembers the chat until you start a new one.

## Quick start

You need [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/ZIADothman00/data-analyst-agent.git
cd data-analyst-agent
uv sync
uv run streamlit run app.py
```

The app opens in **Demo** mode: three questions on a sample file, free and without an API key.
The demo's answers and steps are scripted, so it cannot answer anything else. The queries, numbers
and charts are real.

On Windows, keep the project in a short path such as `C:\projects`. Very long paths stop
`pyarrow` from loading. The first start can take about half a minute.

### Use your own files

This needs a Claude Console account with credits. Sign in, then choose **Claude API** in the sidebar.

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

The default model is `claude-opus-5-6`. Set `ANALYST_MODEL` to use another one, for example
`claude-sonnet-5-6` at half the price. The sidebar shows an estimated cost for the chat.

You can ask in any language Claude supports, and the answer comes back in the same one.

## How it works

```mermaid
flowchart LR
    X[Excel / CSV] --> D[(DuckDB in memory)]
    Q[Question] --> M{Claude}
    M -- run_sql --> D
    D -- rows or error --> M
    M -- create_chart --> C[Chart]
    D -- values --> C
    M --> A[Answer]
```

The model decides what to look at next and the code does it, until the model has an answer.
SQL errors go back to the model so that it can correct itself.

| File | Purpose |
|---|---|
| `analyst/data.py` | Cleans the sheets and loads them into a locked-down database |
| `analyst/charts.py` | Draws charts from query results |
| `analyst/tools.py` | Defines and runs the two tools the model can call |
| `analyst/agent.py` | The agent loop |
| `analyst/demo.py` | The scripted demo |
| `app.py` | The web page |

There is also a seven-part [walkthrough with exercises](docs/lessons.md), in Arabic.

## Safety and privacy

- The model writes SQL, not Python. The database is in memory, has no file or network access,
  accepts one `SELECT` at a time, and stops slow queries.
- Chart values come from the database, never from the model's text.
- In Claude API mode, column names, the first 3 rows of each sheet and query results are sent to
  Anthropic. Do not upload sensitive data without permission.
- The app only accepts connections from your own machine. Add sign-in and usage limits before hosting it.

## Known limits

- The Claude API mode has been tested with a stand-in client, not yet against the live API.
- An explanation can be wrong even when its numbers are right. Check the steps before acting on it.
- Each sheet should hold one table. Merged cells or several tables in a sheet may be misread.
- The old `.xls` format is not supported. Save the file as `.xlsx`.

## Tests

```bash
uv run pytest
```

The tests never call the API, so they are free to run.

## License

[MIT](LICENSE)
