"""All configuration comes from environment variables (or a root `.env` file)."""

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    # replay: recorded answers, no LLM server needed. live: the on-prem model. record: live + save answers.
    llm_mode: Literal["replay", "live", "record"] = "replay"
    llm_base_url: str = "http://localhost:8080/v1"
    llm_model: str = "qwen3.8-27b"
    llm_api_key: str = "not-needed"

    # Ports 81xx: 8000-8002 are often taken by other local tools.
    orchestrator_port: int = 8100
    data_agent_port: int = 8101
    mcp_port: int = 8102
    app_api_port: int = 8103
    mcp_url: str = "http://127.0.0.1:8102/mcp"
    data_agent_url: str = "http://127.0.0.1:8101"
    app_api_url: str = "http://127.0.0.1:8103"
    # fixture: tiny hand-checkable dataset (210 EUR). demo: generated year of PnL.
    dataset: Literal["fixture", "demo"] = "demo"

    log_format: Literal["console", "json"] = "console"
    log_level: str = "INFO"


settings = Settings()
