from data_agent.agent import data_part, read_data_part
from google.genai import types


def test_data_part_round_trip():
    query = {"measures": ["pnl_daily"], "dimensions": ["desk"]}
    assert read_data_part(types.Content(role="user", parts=[data_part(query)])) == query


def test_text_message_is_not_a_query():
    assert read_data_part(types.Content(role="user", parts=[types.Part(text="pourquoi ?")])) is None
