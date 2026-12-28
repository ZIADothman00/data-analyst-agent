"""The web page. Run it with:  uv run streamlit run app.py"""

from __future__ import annotations

import hashlib

import pandas as pd
import streamlit as st

from analyst.agent import Agent, AgentError, Answer, Step
from analyst.data import Database, DataError, read_tables
from analyst.demo import SCRIPTS, DemoClient
from analyst.sample import SAMPLE_PATH

DEMO, LIVE = "Demo", "Claude API"
LIVE_SUGGESTIONS = [
    "Summarize this data and its main trends",
    "What stands out as unusual?",
    "Are there any data quality problems?",
]

STYLE = """<style>
.stMainBlockContainer, [data-testid="stBottomBlockContainer"] {
  max-width: 800px; padding-inline: 1rem;
}
.stMainBlockContainer { padding-top: 3rem; }
.st-key-suggestions button {
  justify-content: flex-start; text-align: left; min-height: 5rem; padding: 1rem;
}
.st-key-suggestions button > div { justify-content: flex-start; width: 100%; }
.st-key-suggestions button:hover { background: #eef5fd; }
.st-key-suggestions button p { white-space: normal; font-weight: 500; }
[class*="st-key-turn-"] { padding-bottom: 1.5rem; }
</style>"""


def safe_markdown(text: str) -> str:
    """Block remote images, which a malicious cell could use to leak data, and stray LaTeX."""
    return text.replace("![", "!\\[").replace("$", "\\$")


def api_error_message(error: Exception) -> str:
    import anthropic  # slow to load, and the demo does not need it

    if isinstance(error, anthropic.AuthenticationError):
        return "The API key was rejected. Check the value of ANTHROPIC_API_KEY."
    if isinstance(error, anthropic.RateLimitError):
        return "Too many requests right now. Wait a minute and try again."
    if isinstance(error, anthropic.APIConnectionError):
        return "Could not reach the API. Check your internet connection."
    if isinstance(error, anthropic.APIStatusError):
        return f"The API returned an error ({error.status_code}): {error.message}"
    if isinstance(error, TypeError) and "authentication" in str(error):
        return "No API key found. Set ANTHROPIC_API_KEY and restart the app, or use the demo."
    raise error


def load_agent(mode: str, content: bytes, filename: str) -> Agent:
    """Keep one agent per file and mode, so that follow-up questions remember the chat."""
    source = (mode, filename, hashlib.sha256(content).hexdigest())
    if st.session_state.get("source") != source:
        database = Database(read_tables(content, filename))
        if mode == DEMO:
            client = DemoClient()
        else:
            import anthropic

            client = anthropic.Anthropic()
        st.session_state.agent = Agent(client, database)
        st.session_state.chat = []
        st.session_state.question = None
        st.session_state.source = source
    return st.session_state.agent


def ask(question: str) -> None:
    st.session_state.question = question


def new_chat() -> None:
    st.session_state.source = None


def forget_file() -> None:
    st.session_state.upload = None


def step_label(step: Step) -> str:
    label = step.arguments.get("purpose") or step.arguments.get("title") or step.name
    return safe_markdown(str(label))


def show_table(frame: pd.DataFrame, height: int | str = "auto") -> None:
    """A table with readable dates and thousands separators."""
    formats = {}
    for name in frame.columns:
        values = frame[name]
        if pd.api.types.is_datetime64_any_dtype(values):
            if (values.dropna() == values.dropna().dt.normalize()).all():
                formats[name] = st.column_config.DateColumn(format="D MMM YYYY")
        elif pd.api.types.is_numeric_dtype(values) and values.abs().max() >= 10_000:
            formats[name] = st.column_config.NumberColumn(format="localized")
    st.dataframe(frame, hide_index=True, column_config=formats, height=height)


def show_step(number: int, step: Step) -> None:
    st.markdown(f"**{number}. {step_label(step)}**")
    st.code(str(step.arguments.get("sql", "")), language="sql", wrap_lines=True)
    if step.output.is_error:
        st.warning("This query failed, so the agent tried again.", icon=":material/error:")
        st.text(step.output.content)
    elif step.output.table is not None:
        show_table(step.output.table)


def show_turn(turn: int, question: str, steps: list[Step], answer: Answer) -> None:
    """Conclusion first, then the charts, then the work behind them."""
    with st.container(key=f"turn-{turn}"):
        st.subheader(safe_markdown(question), anchor=False)
        st.markdown(safe_markdown(answer.text))
        for number, step in enumerate(steps):
            if step.output.figure is None:
                continue
            with st.container(border=True):
                st.plotly_chart(
                    step.output.figure,
                    key=f"chart-{turn}-{number}",
                    theme=None,
                    config={"displaylogo": False, "displayModeBar": False},
                )
                st.download_button(
                    "Download chart data",
                    step.output.table.to_csv(index=False).encode("utf-8-sig"),
                    file_name="chart-data.csv",
                    mime="text/csv",
                    key=f"download-{turn}-{number}",
                    icon=":material/download:",
                    type="tertiary",
                    on_click="ignore",
                )
        if steps:
            count = f"{len(steps)} step" + ("s" if len(steps) > 1 else "")
            with st.expander(f"How I got this: {count}", icon=":material/database:"):
                for number, step in enumerate(steps, start=1):
                    show_step(number, step)


def run_turn(agent: Agent, question: str) -> None:
    """Show progress while the agent works. The finished turn is drawn by show_turn."""
    st.subheader(safe_markdown(question), anchor=False)
    steps: list[Step] = []
    status = st.status("Analyzing your data...", expanded=True)
    try:
        for item in agent.ask(question):
            if isinstance(item, Answer):
                st.session_state.chat.append((question, steps, item))
            else:
                steps.append(item)
                icon = ":material/error:" if item.output.is_error else ":material/check:"
                status.markdown(f"{icon} {step_label(item)}")
    except AgentError as error:
        message = str(error)
    except Exception as error:  # anything unexpected is raised again
        message = api_error_message(error)
    else:
        st.rerun()
    status.update(label="Stopped", state="error", expanded=False)
    st.error(safe_markdown(message))


def show_suggestions(title: str, questions: list[str]) -> None:
    if not questions:
        return
    st.caption(title)
    with st.container(key="suggestions"):
        for column, question in zip(st.columns(len(questions)), questions, strict=True):
            column.button(question, on_click=ask, args=(question,), width="stretch")


def show_preview(agent: Agent) -> None:
    tables = agent.database.tables
    for tab, frame in zip(st.tabs(list(tables)), tables.values(), strict=True):
        with tab:
            show_table(frame.head(100), height=300)
            shown = "" if len(frame) <= 100 else ", first 100 shown"
            st.caption(f"{len(frame):,} rows, {len(frame.columns)} columns{shown}")


def upload_page() -> None:
    st.title("Analyze your own file", anchor=False)
    st.markdown("Upload a spreadsheet, then ask about it in plain language.")
    upload = st.file_uploader("Excel or CSV file", type=["xlsx", "csv"])
    st.caption(
        ":material/lock: The whole file is never sent. Anthropic receives the first 3 rows of each "
        "sheet and the query results. Usage is billed to your API account."
    )
    if upload is not None:
        content = upload.getvalue()
        try:
            read_tables(content, upload.name)
        except DataError as error:
            st.error(safe_markdown(str(error)))
        else:
            st.session_state.upload = (upload.name, content)
            st.rerun()


st.set_page_config(page_title="Data Analyst Agent", page_icon=":material/insights:", layout="wide")
st.html(STYLE)

with st.sidebar:
    st.markdown("### :material/insights: Data Analyst")
    mode = st.radio(
        "Mode",
        [DEMO, LIVE],
        captions=["Sample file, scripted answers, free", "Your own files, real AI, paid"],
    )

if mode == LIVE and st.session_state.get("upload") is None:
    upload_page()
    st.stop()

if mode == DEMO:
    filename, content = SAMPLE_PATH.name, SAMPLE_PATH.read_bytes()
else:
    filename, content = st.session_state.upload
agent = load_agent(mode, content, filename)

typed = st.chat_input(f"Ask about {filename}")
if typed:
    ask(typed)
question = st.session_state.question
st.session_state.question = None
chat = st.session_state.chat
suggestions = list(SCRIPTS) if mode == DEMO else LIVE_SUGGESTIONS

if not chat and not question:
    st.title(f"What do you want to know about {safe_markdown(filename)}?", anchor=False)
    show_suggestions("Start with one of these, or type your own below", suggestions)
    st.space("small")
    show_preview(agent)
else:
    for turn, (asked, steps, answer) in enumerate(chat):
        show_turn(turn, asked, steps, answer)
    if question:
        run_turn(agent, question)
    already_asked = {asked for asked, _, _ in chat} | {question}
    show_suggestions("Ask next", [s for s in suggestions if s not in already_asked])

with st.sidebar:
    st.divider()
    rows = sum(map(len, agent.database.tables.values()))
    st.markdown(f":material/table: **{safe_markdown(filename)}**")
    st.caption(f"{len(agent.database.tables)} sheets, {rows:,} rows")
    if mode == LIVE:
        st.button(
            "Change file", icon=":material/upload_file:", on_click=forget_file, width="stretch"
        )
    if chat:
        with st.popover("View data", icon=":material/visibility:", width="stretch"):
            show_preview(agent)
        st.button("New chat", icon=":material/add:", on_click=new_chat, width="stretch")
    if mode == LIVE and agent.usage.output:
        cost = agent.usage.cost(agent.model)
        tokens = agent.usage.input + agent.usage.cache_read + agent.usage.cache_write
        st.metric("Estimated cost", "Unknown" if cost is None else f"${cost:.3f}")
        st.caption(f"{tokens:,} tokens in, {agent.usage.output:,} out. Model: {agent.model}")
