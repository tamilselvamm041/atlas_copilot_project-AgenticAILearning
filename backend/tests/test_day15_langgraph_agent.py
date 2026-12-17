import day14_handbuilt_agent as day14
import day15_langgraph_agent as day15


def test_langgraph_routes_tools_and_returns_budget_fallback():
    graph = day15.build_graph(day14.ScriptedChat())
    initial_state = {
        "messages": [
            {"role": "system", "content": day14.SYSTEM_PROMPT},
            {"role": "user", "content": day14.GOAL},
        ],
        "model_calls": 0,
        "max_model_calls": 3,
        "tool_steps": [],
        "stop_reason": "",
        "budget_event": None,
        "answer": "",
    }

    result = graph.invoke(initial_state)

    assert result["stop_reason"] == "max_model_calls"
    assert result["model_calls"] == 3
    assert [step.tool for step in result["tool_steps"]] == [
        "search_kb",
        "lookup_tickets",
        "calculator",
    ]
    assert result["tool_steps"][2].observation == "280"
    assert result["budget_event"] == {
        "event": "budget_exceeded",
        "reason": "max_model_calls",
        "model_calls": 3,
        "limit": 3,
    }
    assert "budget was exceeded" in result["answer"]
    assert "Calculation result: 280" in result["answer"]


def test_langgraph_returns_model_answer_without_calling_tools():
    class FinalAnswerModel:
        def chat(self, messages, tools):
            return day14.ModelReply("The issue is resolved.", [], 12)

    graph = day15.build_graph(FinalAnswerModel())
    initial_state = {
        "messages": [
            {"role": "system", "content": day14.SYSTEM_PROMPT},
            {"role": "user", "content": day14.GOAL},
        ],
        "model_calls": 0,
        "max_model_calls": 3,
        "tool_steps": [],
        "stop_reason": "",
        "budget_event": None,
        "answer": "",
    }

    result = graph.invoke(initial_state)

    assert result["stop_reason"] == "final"
    assert result["answer"] == "The issue is resolved."
    assert result["tool_steps"] == []
