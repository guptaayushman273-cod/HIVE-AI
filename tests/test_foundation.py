from pathlib import Path

import pytest

from hive.agents.base import AgentRequest, AgentResult
from hive.agents.registry import AgentRegistry
from hive.config import Settings
from hive.core.orchestrator import Orchestrator
from hive.knowledge.store import KnowledgeStore


class EchoAgent:
    name = "echo"
    capabilities = ("test.echo",)

    def run(self, request: AgentRequest) -> AgentResult:
        return AgentResult(self.name, "success", request.task.upper())


def test_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "HIVE_ENV", "HIVE_LOG_LEVEL", "HIVE_DATA_DIR",
        "HIVE_MAX_CONCURRENT_AGENTS", "HIVE_NETWORK_ENABLED",
        "HIVE_MODEL_PROVIDER",
    ):
        monkeypatch.delenv(key, raising=False)
    settings = Settings.from_env()
    assert settings.max_concurrent_agents == 2
    assert settings.network_enabled is False
    assert settings.model_provider == "mock"


def test_registry_and_orchestrator() -> None:
    registry = AgentRegistry()
    registry.register(EchoAgent())
    result = Orchestrator(registry).execute("test.echo", "hello hive")
    assert result.status == "success"
    assert result.output == "HELLO HIVE"


def test_registry_rejects_duplicate() -> None:
    registry = AgentRegistry()
    registry.register(EchoAgent())
    with pytest.raises(ValueError):
        registry.register(EchoAgent())


def test_knowledge_store_keeps_provenance(tmp_path: Path) -> None:
    store = KnowledgeStore(tmp_path / "hive.sqlite3")
    record_id = store.add("HIVE notes", "agent architecture", "https://example.org/docs")
    found = store.search("architecture")
    assert found[0]["id"] == record_id
    assert found[0]["source_uri"] == "https://example.org/docs"


def test_knowledge_store_rejects_empty_source(tmp_path: Path) -> None:
    store = KnowledgeStore(tmp_path / "hive.sqlite3")
    with pytest.raises(ValueError):
        store.add("title", "content", "")
