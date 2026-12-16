import re
from pathlib import Path

from agent import dispatcher, graph, main
from agent.tests.conftest import only_waiting
from agent.tests.test_dispatcher import declines
from backend.tests.versions import add_version

CLAIM_AGENT = ["tools", "graph", "main", "harness", "dispatcher"]


def test_a_dispatch_builds_its_claim_agents_from_the_runs_version(api, monkeypatch):
    built, instructions = [], []
    build_graph = graph.build_graph

    def model(built_from):
        built.append(built_from)
        return declines("CLM-1001")

    def record(llm, saver, text):
        instructions.append(text)
        return build_graph(llm, saver, text)

    monkeypatch.setattr(main, "model", model)
    monkeypatch.setattr(graph, "build_graph", record)
    add_version(2, "current", model="google/gemini-3.5-flash-lite")
    only_waiting("CLM-1001")
    dispatcher.dispatch(1)
    assert built == [
        {
            "version": 2,
            "instructions": "Instructions 2.",
            "model": "google/gemini-3.5-flash-lite",
            "reasoning_effort": "medium",
        }
    ]
    assert instructions == ["Instructions 2."]
    run = api.get("/api/dispatches/latest").json()["run"]
    assert (run["config_version"], run["model"]) == (2, "google/gemini-3.5-flash-lite")


def test_a_run_with_no_reasoning_effort_records_default(api, monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    only_waiting("CLM-1001")
    dispatcher.dispatch(1, lambda _: declines("CLM-1001"))
    run = api.get("/api/dispatches/latest").json()["run"]
    assert (run["model"], run["reasoning_effort"]) == ("openrouter/free", "default")


def test_the_claim_agent_cant_read_the_scoreboard():
    for name in CLAIM_AGENT:
        source = (Path(graph.__file__).parent / f"{name}.py").read_text("utf-8")
        for route in ("/api/evaluations", "/rounds", "/api/recipes", "/api/handlers"):
            assert route not in source, f"{name} names {route}"
        assert "handler_decisions" not in source
        assert "improver" not in re.findall(r"^(?:from|import) .*", source, re.M)
        reads = re.findall(r"/api/configurations[^\"]*", source)
        assert all(read.endswith("/agent") for read in reads), name
