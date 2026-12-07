"""Base contract for executable tools."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from execution.models.tool import ToolCategory, ToolMetadata

if TYPE_CHECKING:
    from execution.core.context import ExecutionContext
    from execution.models.tool import ToolResult


class BaseTool(ABC):
    """Common metadata and execution contract for registered tools."""

    def __init__(
        self,
        name: str,
        description: str,
        category: ToolCategory,
        requires_auth: bool = True,
        timeout_seconds: int = 30,
        idempotent: bool = False,
        tags: Optional[List[str]] = None,
        read_only: bool = False,
    ):
        self.name = name
        self.description = description
        self.category = category
        self.requires_auth = requires_auth
        self.timeout_seconds = timeout_seconds
        self.idempotent = idempotent
        self.tags = tags or []
        self.read_only = read_only

    @abstractmethod
    async def execute(
        self,
        params: Dict[str, Any],
        context: Optional[ExecutionContext] = None,
    ) -> ToolResult:
        """Execute the tool."""

    @abstractmethod
    def get_parameter_schema(self) -> Dict[str, Any]:
        """Return the JSON schema for tool parameters."""

    async def validate(self, params: Dict[str, Any]) -> bool:
        """Apply additional tool-specific parameter validation."""
        return True

    def get_response_schema(self) -> Optional[Dict[str, Any]]:
        """Return an optional JSON schema for tool results."""
        return None

    def get_metadata(self) -> ToolMetadata:
        """Return metadata used by the tool registry."""
        return ToolMetadata(
            name=self.name,
            description=self.description,
            category=self.category,
            requires_auth=self.requires_auth,
            parameter_schema=self.get_parameter_schema(),
            timeout_seconds=self.timeout_seconds,
            idempotent=self.idempotent,
            tags=self.tags,
            response_schema=self.get_response_schema(),
            read_only=self.read_only,
        )

    async def _execute_with_timing(
        self,
        params: Dict[str, Any],
        context: Optional[ExecutionContext] = None,
    ) -> ToolResult:
        """Provide the execution hook used by timeout handling."""
        return await self.execute(params, context)
