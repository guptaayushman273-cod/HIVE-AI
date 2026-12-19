"""Minimal contract shared by HIVE specialist agents."""

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True, slots=True)
class AgentRequest:
    task: str
    inputs: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class AgentResult:
    agent_name: str
    status: str
    output: str
    notes: tuple[str, ...] = ()


class Agent(Protocol):
    name: str
    capabilities: tuple[str, ...]

    def run(self, request: AgentRequest) -> AgentResult:
        """Execute one bounded task and return a structured result."""
