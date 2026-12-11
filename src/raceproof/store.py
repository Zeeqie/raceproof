"""Data model and the Store interface.

Two backends will implement Store: an in-memory simulator and DynamoDB.
Everything else (Planner, Enactor, Cleanup, Resolver) talks only to Store.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class Plan:
    """One generation of the DNS plan: which IPs an endpoint should serve."""

    generation: int
    ips: tuple[str, ...]


@dataclass(frozen=True)
class EndpointState:
    """What an endpoint currently points at."""

    active_generation: int  # 0 means nothing applied yet


class Store(ABC):
    """The only shared state in the system. All races happen through it."""

    # --- plans table ---
    @abstractmethod
    def put_plan(self, plan: Plan) -> None: ...

    @abstractmethod
    def get_plan(self, generation: int) -> Plan | None: ...

    @abstractmethod
    def latest_generation(self) -> int:
        """Highest plan generation stored, or 0 if none."""

    @abstractmethod
    def list_generations(self) -> list[int]: ...

    @abstractmethod
    def delete_plan(self, generation: int) -> None:
        """Unconditional delete. The buggy cleanup uses this."""

    # --- endpoints table ---
    @abstractmethod
    def get_endpoint(self, endpoint: str) -> EndpointState: ...

    @abstractmethod
    def set_endpoint(self, endpoint: str, generation: int) -> None:
        """Unconditional write. The buggy Enactor uses this."""
