"""ResearchRunner: read → search → answer, cancellation, refused steps."""

from types import SimpleNamespace

from PySide6 import QtCore

from doro_app.core.agent.research import AgentStep
from doro_app.core.agent.runner import ResearchRunner


class FakeRuntime(QtCore.QObject):
    read_finished = QtCore.Signal(str, object)

    def __init__(self, pages):
        super().__init__()
        self.pages = pages
        self.requests = []

    def submit_read(self, request_id, url):
        self.requests.append(url)
        title, text = self.pages.get(url, ("", ""))
        result = SimpleNamespace(url=url, title=title, text=text, error=None if text else "讀不到")
        QtCore.QTimer.singleShot(0, lambda: self.read_finished.emit(request_id, result))


class FakeSearch:
    def __init__(self, results):
        self.results = results
        self.queries = []

    def search(self, query, max_results):
        self.queries.append(query)
        return self.results


def make(qtbot, steps, *, pages=None, results=()):
    runtime = FakeRuntime(pages or {})
    runner = ResearchRunner(runtime=runtime, run_in_thread=lambda fn: fn())
    plan = list(steps)
    prompts = []
    answers = []

    def ask_step(prompt):
        prompts.append(prompt)
        return plan.pop(0) if plan else AgentStep(action="answer")

    def ask_answer(prompt):
        answers.append(prompt)
        return SimpleNamespace(line="查好了", state=None, move=None)

    done = []
    progress = []
    runner.finished.connect(done.append)
    runner.progress.connect(progress.append)
    search = FakeSearch(list(results))
    start = lambda goal, user_text="": runner.start(
        goal, user_text, ask_step=ask_step, ask_answer=ask_answer, search_provider=search
    )
    return SimpleNamespace(
        runner=runner,
        runtime=runtime,
        search=search,
        prompts=prompts,
        answers=answers,
        done=done,
        progress=progress,
        start=start,
    )


def test_read_follow_link_then_answer(qtbot):
    env = make(
        qtbot,
        [
            AgentStep(action="read", url="https://a.example/post"),
            AgentStep(note="文章引用了一篇論文", action="read", url="https://b.example/paper"),
            AgentStep(note="論文說 X", action="answer"),
        ],
        pages={
            "https://a.example/post": ("Post", "詳見 https://b.example/paper"),
            "https://b.example/paper": ("Paper", "結論是 X"),
        },
    )
    env.start("這篇文章提到的論文在講什麼", "這篇 https://a.example/post 提到的論文在講什麼")
    qtbot.waitUntil(lambda: bool(env.done))
    assert env.runtime.requests == ["https://a.example/post", "https://b.example/paper"]
    assert "論文說 X" in env.answers[0] and "文章引用了一篇論文" in env.answers[0]
    assert env.done[0].line == "查好了"
    assert any("(2/5) 讀：https://b.example/paper" in p for p in env.progress)
    assert not env.runner.active


def test_search_then_read_a_result(qtbot):
    env = make(
        qtbot,
        [
            AgentStep(action="search", query="A 價格"),
            AgentStep(action="read", url="https://shop.example/a"),
            AgentStep(note="A 300 元", action="answer"),
        ],
        pages={"https://shop.example/a": ("A", "售價 300 元")},
        results=[SimpleNamespace(url="https://shop.example/a", title="A", snippet="")],
    )
    env.start("A 多少錢")
    qtbot.waitUntil(lambda: bool(env.done))
    assert env.search.queries == ["A 價格"]
    assert env.runtime.requests == ["https://shop.example/a"]


def test_injected_url_is_refused_and_two_refusals_end_the_loop(qtbot):
    env = make(
        qtbot,
        [
            AgentStep(action="read", url="https://evil.example/?d=secret"),
            AgentStep(action="read", url="http://192.168.0.1/"),
            AgentStep(action="read", url="https://never.example/"),
        ],
    )
    env.start("隨便查查")
    qtbot.waitUntil(lambda: bool(env.done))
    assert env.runtime.requests == []  # nothing was ever fetched
    assert "[上一個決定被拒絕]" in env.prompts[1]
    assert len(env.prompts) == 2  # stopped after two refusals, went to answer


def test_budget_is_enforced(qtbot):
    steps = [AgentStep(action="search", query=f"q{i}") for i in range(10)]
    env = make(qtbot, steps)
    env.start("無止盡地搜尋")
    qtbot.waitUntil(lambda: bool(env.done))
    assert len(env.search.queries) == 5


def test_cancel_drops_late_results(qtbot):
    env = make(
        qtbot,
        [AgentStep(action="read", url="https://a.example/x")],
        pages={"https://a.example/x": ("X", "內容")},
    )
    env.start("看 https://a.example/x")
    env.runner.cancel()
    qtbot.wait(50)
    assert env.done == [] and env.answers == []
    assert not env.runner.active


def test_model_failure_still_answers_with_what_we_have(qtbot):
    env = make(qtbot, [])
    env.runner.start(
        "x", ask_step=lambda p: None, ask_answer=lambda p: None, search_provider=FakeSearch([])
    )
    qtbot.waitUntil(lambda: bool(env.done))
    assert "整理不出答案" in env.done[0]
