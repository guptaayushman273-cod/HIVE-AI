"""Small deterministic orchestrator; planning and model calls are future adapters."""

from hive.agents.base import AgentRequest, AgentResult
from hive.agents.registry import AgentRegistry


class Orchestrator:
    def __init__(self, registry: AgentRegistry) -> None:
        self._registry = registry

    def execute(self, capability: str, task: str) -> AgentResult:
        if not task.strip():
            raise ValueError("Task cannot be empty")
        agent = self._registry.get_for_capability(capability)
        return agent.run(AgentRequest(task=task))
