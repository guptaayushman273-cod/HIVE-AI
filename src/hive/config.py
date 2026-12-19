"""Typed configuration with conservative resource and security defaults."""

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Settings:
    environment: str = "development"
    log_level: str = "INFO"
    data_dir: Path = Path("./data")
    max_concurrent_agents: int = 2
    network_enabled: bool = False
    model_provider: str = "mock"

    @classmethod
    def from_env(cls) -> "Settings":
        raw_concurrency = os.getenv("HIVE_MAX_CONCURRENT_AGENTS", "2")
        try:
            concurrency = int(raw_concurrency)
        except ValueError as exc:
            raise ValueError("HIVE_MAX_CONCURRENT_AGENTS must be an integer") from exc
        if not 1 <= concurrency <= 16:
            raise ValueError("HIVE_MAX_CONCURRENT_AGENTS must be between 1 and 16")

        raw_network = os.getenv("HIVE_NETWORK_ENABLED", "false").strip().lower()
        if raw_network not in {"true", "false", "1", "0", "yes", "no"}:
            raise ValueError("HIVE_NETWORK_ENABLED must be a boolean value")

        return cls(
            environment=os.getenv("HIVE_ENV", "development"),
            log_level=os.getenv("HIVE_LOG_LEVEL", "INFO").upper(),
            data_dir=Path(os.getenv("HIVE_DATA_DIR", "./data")),
            max_concurrent_agents=concurrency,
            network_enabled=raw_network in {"true", "1", "yes"},
            model_provider=os.getenv("HIVE_MODEL_PROVIDER", "mock"),
        )
