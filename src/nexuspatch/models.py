from typing import Any, Literal
from pydantic import BaseModel, Field


class IncidentSpec(BaseModel):
    scenario_id: str
    title: str
    service: str
    severity: str
    source_code: str
    error_log: str
    db_telemetry: str
    verification_code: str = ""


class AgentRunResult(BaseModel):
    agent_name: str
    role: str
    mode: str
    start_offset_ms: float
    duration_ms: float
    end_offset_ms: float
    tokens_generated: int
    tokens_per_sec: float
    summary: str
    findings: dict[str, Any] = Field(default_factory=dict)


class PatchProposal(BaseModel):
    scenario_id: str
    root_cause: str
    original_code: str
    patched_code: str
    unified_diff: str
    confidence: float


class RemediationReport(BaseModel):
    scenario_id: str
    mode: Literal["sequential", "parallel_nexus"]
    wall_ms: float
    total_agent_ms: float
    total_tokens: int
    tokens_per_sec: float
    agent_runs: list[AgentRunResult]
    patch: PatchProposal
    verification_passed: bool
    verification_output: str


class CompareSpeedReport(BaseModel):
    scenario_id: str
    sequential: RemediationReport
    parallel_nexus: RemediationReport
    speedup_factor: float
    time_saved_ms: float
    both_verified: bool
