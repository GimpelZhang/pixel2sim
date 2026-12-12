"""Unit tests for the text-form tool-call fallback parser."""

from __future__ import annotations

from p2s.agents.llm_client import parse_text_tool_calls


def test_xml_tool_call_is_parsed():
    text = (
        'Rewriting with corrected dimensions.\n'
        '<tool_call><function=write_program>'
        '<parameter=object>demo</parameter>'
        '<parameter=source>from p2s.dsl import Program\n'
        'p = Program("x")\np.build()</parameter>'
        '</function></tool_call>'
    )
    uses = parse_text_tool_calls(text)
    assert len(uses) == 1
    assert uses[0].name == "write_program"
    assert uses[0].input["object"] == "demo"
    assert uses[0].input["source"].startswith("from p2s.dsl")


def test_numeric_parameter_is_decoded():
    text = ('<tool_call><function=fit>'
            '<parameter=max_seconds>12.5</parameter>'
            '</function></tool_call>')
    uses = parse_text_tool_calls(text)
    assert uses[0].input["max_seconds"] == 12.5


def test_bare_function_tag_is_accepted():
    text = '<function=finish><parameter=summary>done</parameter>'
    uses = parse_text_tool_calls(text)
    assert uses and uses[0].name == "finish"


def test_fenced_json_tool_call_is_parsed():
    text = ('```json\n{"name": "build", "arguments": {"object": "demo"}}\n```')
    uses = parse_text_tool_calls(text)
    assert uses[0].name == "build"
    assert uses[0].input == {"object": "demo"}


def test_plain_text_returns_nothing():
    assert parse_text_tool_calls("I think the box should be 10 cm wide.") == []
