from streamlit.testing.v1 import AppTest

from analyst.demo import SCRIPTS


def test_demo_questions_show_steps_and_an_answer():
    app = AppTest.from_file("../app.py", default_timeout=90).run()
    assert not app.exception
    for count, question in enumerate(SCRIPTS, start=1):
        next(b for b in app.button if b.label == question).click().run()
        assert not app.exception and not app.error
        assert len(app.subheader) == count
    next(b for b in app.button if b.label == "New chat").click().run()
    assert not app.exception and not app.subheader


def test_live_mode_asks_for_a_file():
    app = AppTest.from_file("../app.py", default_timeout=90).run()
    app.sidebar.radio[0].set_value("Claude API").run()
    assert not app.exception
    assert app.file_uploader and not app.chat_input


def test_live_mode_without_a_key_explains_what_to_do(monkeypatch):
    from analyst.sample import SAMPLE_PATH

    class NoKeyClient:
        class beta:
            class messages:
                @staticmethod
                def create(**_):
                    raise TypeError("Could not resolve authentication method.")

    monkeypatch.setattr("anthropic.Anthropic", NoKeyClient)
    app = AppTest.from_file("../app.py", default_timeout=90).run()
    app.sidebar.radio[0].set_value("Claude API").run()
    app.file_uploader[0].upload("sales.xlsx", SAMPLE_PATH.read_bytes()).run()
    app.chat_input[0].set_value("total?").run()
    assert not app.exception
    assert "ANTHROPIC_API_KEY" in app.error[0].value
