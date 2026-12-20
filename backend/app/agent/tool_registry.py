import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy.orm import Session

from app.agent.policies import ActionRiskTier, ToolPermissionPolicy
from app.core.exceptions import (
    ConflictError,
    ExternalServiceError,
    ForbiddenError,
    NotFoundError,
    ValidationDomainError,
)
from app.core.logging import redact_sensitive_value
from app.modules.auth.models import User, UserRole
from app.modules.rag.embeddings.base import EmbeddingProvider

logger = logging.getLogger("app.agent.tool_registry")


class ToolExecutionContext(BaseModel):
    """Runtime execution context bound to an authenticated actor and DB session."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    db: Session
    actor: User
    conversation_id: UUID | None = None
    journey_id: UUID | None = None
    requested_language: str = "en"
    explicit_approval_granted: bool = False
    embedding_provider: EmbeddingProvider | None = None
    idempotency_key: str | None = None


class ToolResult(BaseModel):
    """Validated result envelope returned by any tool execution."""

    tool_name: str
    success: bool
    summary: str
    data: Any = None
    error: str | None = None
    error_type: str | None = None
    requires_confirmation: bool = False
    pending_action: dict[str, Any] | None = None
    activity_label: str | None = None
    elapsed_ms: int = 0


@dataclass(frozen=True, slots=True)
class RegisteredTool:
    """Metadata, schemas, permission tier, and handler for a single agent tool."""

    name: str
    category: str
    description: str
    activity_label: str
    input_schema: type[BaseModel]
    output_schema: type[BaseModel]
    risk_tier: ActionRiskTier
    allowed_roles: tuple[UserRole, ...]
    handler: Callable[[ToolExecutionContext, Any], BaseModel]

    def to_openai_tool(self) -> dict[str, Any]:
        """Serialize this tool into an OpenAI/Azure OpenAI function-calling schema."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.input_schema.model_json_schema(),
            },
        }


class AgentToolRegistry:
    """Central registry enforcing RBAC, schema validation, and audit logging."""

    def __init__(self) -> None:
        self._tools: dict[str, RegisteredTool] = {}

    def register(self, tool: RegisteredTool) -> None:
        """Register a validated backend tool; rejects duplicate tool names."""
        if tool.name in self._tools:
            raise ValueError(f"Duplicate agent tool registration: '{tool.name}'")
        self._tools[tool.name] = tool

    def register_many(self, tools: list[RegisteredTool]) -> None:
        """Register a batch of tools sequentially."""
        for tool in tools:
            self.register(tool)

    def get(self, name: str) -> RegisteredTool:
        """Retrieve a tool descriptor by name or raise KeyError if unregistered."""
        if name not in self._tools:
            raise KeyError(f"Unknown agent tool: '{name}'")
        return self._tools[name]

    def has_tool(self, name: str) -> bool:
        """Return True if a tool with this name is registered."""
        return name in self._tools

    def list_tools(self, *, role: UserRole | None = None) -> list[RegisteredTool]:
        """Return registered tools, optionally filtered to those callable by `role`."""
        items = list(self._tools.values())
        if role is not None:
            items = [item for item in items if role in item.allowed_roles]
        return items

    def openai_tools_for_role(self, role: UserRole) -> list[dict[str, Any]]:
        """Return OpenAI tool definitions filtered strictly to the caller's RBAC role."""
        return [tool.to_openai_tool() for tool in self.list_tools(role=role)]

    def execute(
        self,
        name: str,
        *,
        raw_args: dict[str, Any] | None = None,
        ctx: ToolExecutionContext,
        raise_on_forbidden: bool = True,
    ) -> ToolResult:
        """Authorize, validate inputs, execute, validate outputs, and log one tool call."""
        started = time.perf_counter()
        args_payload = raw_args if raw_args is not None else {}

        if name not in self._tools:
            return ToolResult(
                tool_name=name,
                success=False,
                summary=f"Tool '{name}' is not registered.",
                error=f"Unknown tool '{name}'.",
                error_type="UnknownToolError",
            )

        tool = self._tools[name]

        try:
            ToolPermissionPolicy.authorize(
                actor=ctx.actor,
                risk_tier=tool.risk_tier,
                allowed_roles=tool.allowed_roles,
                explicit_approval_granted=ctx.explicit_approval_granted,
            )
            validated_input = tool.input_schema.model_validate(args_payload)
            raw_output = tool.handler(ctx, validated_input)
            validated_output = tool.output_schema.model_validate(raw_output)
        except ForbiddenError as exc:
            self._log_execution(
                tool=tool,
                ctx=ctx,
                args_payload=args_payload,
                success=False,
                error=str(exc),
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
            )
            if raise_on_forbidden:
                raise
            return ToolResult(
                tool_name=tool.name,
                success=False,
                summary=str(exc),
                error=str(exc),
                error_type="ForbiddenError",
                elapsed_ms=round((time.perf_counter() - started) * 1000),
                activity_label=tool.activity_label,
            )
        except (
            ValidationError,
            ExternalServiceError,
            ValidationDomainError,
            NotFoundError,
            ConflictError,
            ValueError,
        ) as exc:
            self._log_execution(
                tool=tool,
                ctx=ctx,
                args_payload=args_payload,
                success=False,
                error=str(exc),
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
            )
            return ToolResult(
                tool_name=tool.name,
                success=False,
                summary=f"Tool '{tool.name}' failed: {exc}",
                error=str(exc),
                error_type=type(exc).__name__,
                elapsed_ms=round((time.perf_counter() - started) * 1000),
                activity_label=tool.activity_label,
            )

        data_dict = validated_output.model_dump(mode="json")
        pending_action = data_dict.get("pending_action")
        requires_confirmation = bool(data_dict.get("requires_confirmation", False))
        summary = str(data_dict.get("summary") or f"Executed '{tool.name}' successfully.")

        self._log_execution(
            tool=tool,
            ctx=ctx,
            args_payload=args_payload,
            success=True,
            error=None,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
        )
        return ToolResult(
            tool_name=tool.name,
            success=True,
            summary=summary,
            data=data_dict,
            elapsed_ms=round((time.perf_counter() - started) * 1000),
            requires_confirmation=requires_confirmation,
            pending_action=pending_action,
            activity_label=tool.activity_label,
        )

    @staticmethod
    def _log_execution(
        *,
        tool: RegisteredTool,
        ctx: ToolExecutionContext,
        args_payload: dict[str, Any],
        success: bool,
        error: str | None,
        elapsed_ms: float,
    ) -> None:
        safe_args = redact_sensitive_value(args_payload)
        logger.info(
            "agent_tool_execution",
            extra={
                "extra": {
                    "tool": tool.name,
                    "category": tool.category,
                    "risk_tier": tool.risk_tier.value,
                    "actor_id": str(ctx.actor.id),
                    "actor_role": ctx.actor.role.value,
                    "success": success,
                    "error": error,
                    "elapsed_ms": round(elapsed_ms, 2),
                    "args": safe_args,
                }
            },
        )
