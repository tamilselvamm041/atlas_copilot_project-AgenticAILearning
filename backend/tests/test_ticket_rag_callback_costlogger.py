import json
import os
from uuid import uuid4

from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from ticket_rag_callback_costlogger import (
    CostLoggerCallback,
    disable_langsmith_tracing,
)


def test_callback_logs_usage_and_estimated_cost(tmp_path):
    log_path = tmp_path / "costs.jsonl"
    callback = CostLoggerCallback("gpt-4o-mini", log_path)
    run_id = uuid4()
    callback.on_llm_start({}, [], run_id=run_id)
    message = AIMessage(
        content="Answer",
        usage_metadata={"input_tokens": 100, "output_tokens": 20, "total_tokens": 120},
        response_metadata={"model_name": "gpt-4o-mini"},
    )

    callback.on_llm_end(
        LLMResult(generations=[[ChatGeneration(message=message)]], llm_output={}),
        run_id=run_id,
    )

    record = json.loads(log_path.read_text(encoding="utf-8"))
    assert record["input_tokens"] == 100
    assert record["output_tokens"] == 20
    assert abs(record["estimated_cost_usd"] - 0.000027) < 1e-12
    assert record["status"] == "success"


def test_callback_marks_unknown_model_cost_unavailable(tmp_path):
    callback = CostLoggerCallback("custom-provider-model", tmp_path / "costs.jsonl")
    response = LLMResult(
        generations=[[]],
        llm_output={
            "model_name": "custom-provider-model",
            "token_usage": {"prompt_tokens": 15, "completion_tokens": 5},
        },
    )

    callback.on_llm_end(response, run_id=uuid4())

    assert callback.records[0]["input_tokens"] == 15
    assert callback.records[0]["output_tokens"] == 5
    assert callback.records[0]["estimated_cost_usd"] is None


def test_callback_is_invoked_by_langchain_model(tmp_path):
    callback = CostLoggerCallback("custom-provider-model", tmp_path / "costs.jsonl")
    model = FakeListChatModel(responses=["Callback received."])

    answer = model.invoke("Test callback", config={"callbacks": [callback]})

    assert answer.content == "Callback received."
    assert len(callback.records) == 1
    assert callback.records[0]["status"] == "success"


def test_disable_langsmith_tracing_overrides_environment(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")

    disable_langsmith_tracing()

    assert os.environ["LANGSMITH_TRACING"] == "false"
    assert os.environ["LANGCHAIN_TRACING_V2"] == "false"
