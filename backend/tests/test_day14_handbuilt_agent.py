import day14_handbuilt_agent as agent


def test_offline_demo_uses_all_tools_then_stops_on_budget():
    budget = agent.Budget(max_steps=3)

    run = agent.run_agent(agent.GOAL, agent.ScriptedChat(), budget)

    assert run.stop_reason == "max_steps"
    assert run.model_calls == 3
    assert [step.tool for step in run.steps] == [
        "search_kb",
        "lookup_tickets",
        "calculator",
    ]
    assert "UDP 500 and 4500" in run.steps[0].observation
    assert "opened 200 minutes ago" in run.steps[1].observation
    assert run.steps[2].observation == "280"
    assert run.budget_event is not None
    assert run.budget_event.event == "budget_exceeded"
    assert run.budget_event.reason == "max_steps"
    assert run.budget_event.model_calls == run.budget_event.limit == 3
    assert "budget was exceeded" in run.answer
    assert "Allow UDP 500 and 4500" in run.answer
    assert "Calculation result: 280" in run.answer


def test_fallback_without_successful_tool_results_asks_for_retry():
    fallback = agent.build_fallback_response(
        [
            agent.Step(
                model_call=1,
                tool="lookup_tickets",
                arguments='{"ticket_id": "T-9999"}',
                observation="No ticket T-9999.",
                ok=False,
                duration_ms=0,
                tokens=100,
            )
        ]
    )

    assert "didn't retrieve supporting information" in fallback
    assert "No ticket T-9999." not in fallback


def test_tool_schemas_expose_the_requested_tools():
    assert set(agent.TOOLS) == {"calculator", "search_kb", "lookup_tickets"}
    schemas = [
        tool.openai_schema()["function"]["name"] for tool in agent.TOOLS.values()
    ]
    assert set(schemas) == set(agent.TOOLS)


def test_calculator_allows_arithmetic_and_rejects_code():
    assert agent.safe_calculate("8*60-(3*60+20)") == 280

    result = agent.dispatch(
        agent.ToolCall(
            call_id="unsafe",
            name="calculator",
            raw_arguments='{"expression": "__import__(\\"os\\").system(\\"whoami\\")"}',
        ),
        agent.TOOLS,
    )

    assert result.ok is False
    assert "Only numeric arithmetic is allowed." in result.text


def test_dispatch_turns_bad_tool_arguments_into_observation():
    result = agent.dispatch(
        agent.ToolCall(
            call_id="invalid",
            name="lookup_tickets",
            raw_arguments='{"ticket_id": "1042"}',
        ),
        agent.TOOLS,
    )

    assert result.ok is False
    assert "Invalid arguments" in result.text
