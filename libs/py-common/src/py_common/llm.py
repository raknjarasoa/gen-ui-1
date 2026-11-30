"""The only place that decides which LLM an agent talks to."""

from pathlib import Path

from google.adk.models.base_llm import BaseLlm
from google.adk.models.lite_llm import LiteLlm

from py_common.config import settings


def make_model(cassette: Path) -> BaseLlm:
    """`cassette` holds the recorded answers used in replay mode (and written in record mode)."""
    if settings.llm_mode == "replay":
        from py_replay import ReplayLlm  # optional extra: libs/extras/py-replay

        return ReplayLlm(cassette=cassette)

    # "openai/" = any server speaking the OpenAI API (vLLM, TGI, LiteLLM proxy...). Tool calling must be on.
    live = LiteLlm(
        model=f"openai/{settings.llm_model}",
        api_base=settings.llm_base_url,
        api_key=settings.llm_api_key,
    )
    if settings.llm_mode == "record":
        from py_replay import RecordingLlm

        return RecordingLlm(inner=live, cassette=cassette)
    return live
