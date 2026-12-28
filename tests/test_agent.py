from types import SimpleNamespace

import pandas as pd
import pytest

from analyst.agent import Agent, AgentError, Answer, Step, Usage
from analyst.data import Database, read_tables
from analyst.demo import SCRIPTS, DemoClient, _reply, match_question
from analyst.sample import SAMPLE_PATH


class FakeClient:
    """Plays back prepared replies and records every request."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **request):
        self.requests.append(request | {"messages": list(request["messages"])})
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def sql(query):
    return _reply(tool=("run_sql", {"purpose": "p", "sql": query}), tool_id="id1")


def make_agent(*replies, **options):
    database = Database({"t": pd.DataFrame({"a": [1, 2]})})
    return Agent(FakeClient(*replies), database, **options)


def test_loop_runs_the_tool_and_returns_its_result_to_the_model():
    agent = make_agent(sql("SELECT sum(a) AS s FROM t"), _reply(text="3"))
    step, answer = agent.ask("total?")
    assert isinstance(step, Step) and answer == Answer("3")
    result = agent.client.requests[1]["messages"][-1]["content"][0]
    assert result["tool_use_id"] == "id1" and '"rows": [[3]]' in result["content"]


def test_sql_errors_are_sent_back_so_the_model_can_fix_them():
    agent = make_agent(sql("SELECT nope FROM t"), sql("SELECT a FROM t"), _reply(text="ok"))
    first, second, _ = agent.ask("q")
    assert first.output.is_error and not second.output.is_error


def test_tools_are_switched_off_on_the_last_step():
    agent = make_agent(sql("SELECT 1"), _reply(text="done"), max_steps=2)
    list(agent.ask("q"))
    choices = [request["tool_choice"]["type"] for request in agent.client.requests]
    assert choices == ["auto", "none"]


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "something_new"])
def test_other_stops_raise_and_leave_the_history_clean(stop):
    cut_off = sql("SELECT 1")
    cut_off.stop_reason = stop
    agent = make_agent(_reply(text="one"), sql("SELECT 1"), cut_off, _reply(text="two"))
    list(agent.ask("q1"))
    with pytest.raises(AgentError):
        list(agent.ask("q2"))
    assert len(agent.messages) == 2
    assert list(agent.ask("q3"))[-1] == Answer("two")


def test_api_errors_leave_the_history_clean():
    agent = make_agent(sql("SELECT 1"), ConnectionError("down"))
    with pytest.raises(ConnectionError):
        list(agent.ask("q"))
    assert agent.messages == []


def test_cost():
    usage = Usage(input=1_000_000, output=100_000)
    assert usage.cost("claude-opus-5-6") == pytest.approx(6.0)
    assert usage.cost("another-model") is None


@pytest.mark.parametrize("question", SCRIPTS)
def test_every_demo_question_works_on_the_sample_file(question):
    database = Database(read_tables(SAMPLE_PATH.read_bytes(), SAMPLE_PATH.name))
    *steps, answer = Agent(DemoClient(), database).ask(question)
    assert not any(step.output.is_error for step in steps)
    assert sum(step.output.figure is not None for step in steps) == 1
    assert answer.text


def test_the_march_answer_finds_the_planted_cause():
    database = Database(read_tables(SAMPLE_PATH.read_bytes(), SAMPLE_PATH.name))
    answer = list(Agent(DemoClient(), database).ask("Why did sales drop in March?"))[-1].text
    assert "Laptop sales in Alexandria" in answer and "24 days" in answer


def test_the_demo_suggests_close_questions_but_never_answers_them():
    march = "Why did sales drop in March?"
    assert match_question(" why did  sales drop in march ") == (march, None)
    assert match_question("why did sales drom in mars") == (None, march)
    assert match_question("Why did sales drop in May?")[0] is None
    assert match_question("What is the weather today?") == (None, None)
