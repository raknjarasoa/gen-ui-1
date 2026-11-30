from py_common.mcp import unwrap_mcp


def test_unwraps_json_text_content():
    assert unwrap_mcp({"content": [{"type": "text", "text": '{"total": 210}'}], "isError": False}) == {"total": 210}


def test_keeps_errors_and_plain_dicts():
    error = {"content": [{"type": "text", "text": "boom"}], "isError": True}
    assert unwrap_mcp(error) == error
    assert unwrap_mcp({"total": 1}) == {"total": 1}
