"""In-memory agent registry with explicit capability routing."""

from hive.agents.base import Agent


class AgentRegistry:
    def __init__(self) -> None:
        self._agents: dict[str, Agent] = {}

    def register(self, agent: Agent) -> None:
        if not agent.name.strip():
            raise ValueError("Agent name cannot be empty")
        if agent.name in self._agents:
            raise ValueError(f"Agent already registered: {agent.name}")
        self._agents[agent.name] = agent

    def get_for_capability(self, capability: str) -> Agent:
        matches = [
            agent for agent in self._agents.values()
            if capability in agent.capabilities
        ]
        if len(matches) != 1:
            raise LookupError(
                f"Expected exactly one agent for capability {capability!r}; "
                f"found {len(matches)}"
            )
        return matches[0]

    def list_agents(self) -> tuple[str, ...]:
        return tuple(sorted(self._agents))
