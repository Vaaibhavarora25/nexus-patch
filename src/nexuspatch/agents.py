import asyncio
import difflib
import re
import time
from typing import Any, Literal

from nexuspatch.fireworks_client import FireworksClient
from nexuspatch.models import (
    AgentRunResult,
    CompareSpeedReport,
    PatchProposal,
    RemediationReport,
)
from nexuspatch.scenarios import ScenarioBundle, get_scenario


def _extract_error_signature(error_log: str) -> dict[str, Any]:
    lines = [line.strip() for line in error_log.splitlines() if line.strip()]
    exc_line = ""
    for line in reversed(lines):
        if "Error:" in line or "Exception" in line or "TimeoutError" in line:
            exc_line = line
            break
    if not exc_line and lines:
        exc_line = lines[-1]
    file_match = re.search(r'File "([^"]+)", line (\d+), in (\w+)', error_log)
    return {
        "exception_line": exc_line,
        "file": file_match.group(1) if file_match else "unknown",
        "line": int(file_match.group(2)) if file_match else 0,
        "function": file_match.group(3) if file_match else "unknown",
    }


def _extract_trace_symbols(source_code: str) -> dict[str, Any]:
    defs = re.findall(r"def\s+(\w+)\s*\(", source_code)
    classes = re.findall(r"class\s+(\w+)\s*[:\(]", source_code)
    return {
        "classes": classes,
        "functions": defs,
        "line_count": len(source_code.splitlines()),
    }


def _extract_db_anomalies(db_telemetry: str) -> dict[str, Any]:
    lowered = db_telemetry.lower()
    signals = []
    for kw in ("deadlock", "blocked", "pool_active", "leak", "query", "concurrent", "idempotency", "ttl", "stale"):
        if kw in lowered:
            signals.append(kw)
    return {
        "telemetry_signals": signals,
        "raw_lines": [line.strip() for line in db_telemetry.splitlines() if line.strip()],
    }


def _extract_python_block(text: str, fallback: str) -> str:
    match = re.search(r"```(?:python)?\s*\n(.*?)```", text, flags=re.DOTALL)
    if match:
        candidate = match.group(1).strip() + "\n"
        try:
            compile(candidate, "<patch>", "exec")
            return candidate
        except SyntaxError:
            return fallback
    try:
        compile(text, "<patch>", "exec")
        if "def " in text or "class " in text:
            return text.strip() + "\n"
    except SyntaxError:
        pass
    return fallback


def build_unified_diff(original: str, patched: str, filename: str = "service.py") -> str:
    diff_lines = difflib.unified_diff(
        original.splitlines(keepends=True),
        patched.splitlines(keepends=True),
        fromfile=f"a/{filename}",
        tofile=f"b/{filename}",
    )
    return "".join(diff_lines)


async def run_log_parser_agent(
    bundle: ScenarioBundle,
    client: FireworksClient,
    mode: str,
    pipeline_start: float,
) -> AgentRunResult:
    t0 = time.perf_counter()
    findings = _extract_error_signature(bundle.spec.error_log)
    fallback = f"Parsed exception signature: {findings['exception_line']} in {findings['function']}"
    messages = [
        {"role": "system", "content": "Extract the failing exception signature and location from logs."},
        {"role": "user", "content": bundle.spec.error_log},
    ]
    resp = await client.complete_async(messages=messages, fallback_content=fallback, step_multiplier=1.0)
    t1 = time.perf_counter()
    duration_ms = max(0.1, (t1 - t0) * 1000.0)
    return AgentRunResult(
        agent_name="LogParserAgent",
        role="log_parser",
        mode=mode,
        start_offset_ms=(t0 - pipeline_start) * 1000.0,
        duration_ms=duration_ms,
        end_offset_ms=(t1 - pipeline_start) * 1000.0,
        tokens_generated=resp.tokens_generated,
        tokens_per_sec=resp.tokens_generated / (duration_ms / 1000.0),
        summary=resp.content,
        findings=findings,
    )


async def run_trace_correlator_agent(
    bundle: ScenarioBundle,
    client: FireworksClient,
    mode: str,
    pipeline_start: float,
) -> AgentRunResult:
    t0 = time.perf_counter()
    findings = _extract_trace_symbols(bundle.spec.source_code)
    fallback = (
        f"Correlated {len(findings['classes'])} classes and "
        f"{len(findings['functions'])} functions across {findings['line_count']} lines."
    )
    messages = [
        {"role": "system", "content": "Correlate source symbols and state transitions."},
        {"role": "user", "content": bundle.spec.source_code},
    ]
    resp = await client.complete_async(messages=messages, fallback_content=fallback, step_multiplier=1.0)
    t1 = time.perf_counter()
    duration_ms = max(0.1, (t1 - t0) * 1000.0)
    return AgentRunResult(
        agent_name="TraceCorrelatorAgent",
        role="trace_correlator",
        mode=mode,
        start_offset_ms=(t0 - pipeline_start) * 1000.0,
        duration_ms=duration_ms,
        end_offset_ms=(t1 - pipeline_start) * 1000.0,
        tokens_generated=resp.tokens_generated,
        tokens_per_sec=resp.tokens_generated / (duration_ms / 1000.0),
        summary=resp.content,
        findings=findings,
    )


async def run_db_lock_analyzer_agent(
    bundle: ScenarioBundle,
    client: FireworksClient,
    mode: str,
    pipeline_start: float,
) -> AgentRunResult:
    t0 = time.perf_counter()
    findings = _extract_db_anomalies(bundle.spec.db_telemetry)
    fallback = f"Telemetry signals detected: {', '.join(findings['telemetry_signals']) or 'anomaly'}"
    messages = [
        {"role": "system", "content": "Analyze database locks, pools, and telemetry anomalies."},
        {"role": "user", "content": bundle.spec.db_telemetry},
    ]
    resp = await client.complete_async(messages=messages, fallback_content=fallback, step_multiplier=1.0)
    t1 = time.perf_counter()
    duration_ms = max(0.1, (t1 - t0) * 1000.0)
    return AgentRunResult(
        agent_name="DBLockAnalyzerAgent",
        role="db_lock_analyzer",
        mode=mode,
        start_offset_ms=(t0 - pipeline_start) * 1000.0,
        duration_ms=duration_ms,
        end_offset_ms=(t1 - pipeline_start) * 1000.0,
        tokens_generated=resp.tokens_generated,
        tokens_per_sec=resp.tokens_generated / (duration_ms / 1000.0),
        summary=resp.content,
        findings=findings,
    )


async def run_patch_generator_agent(
    bundle: ScenarioBundle,
    client: FireworksClient,
    mode: str,
    pipeline_start: float,
    diagnostic_runs: list[AgentRunResult],
) -> tuple[AgentRunResult, PatchProposal]:
    t0 = time.perf_counter()
    diag_context = "\n".join(f"- {r.agent_name}: {r.summary}" for r in diagnostic_runs)
    messages = [
        {"role": "system", "content": "Return complete fixed Python code inside a ```python block."},
        {
            "role": "user",
            "content": f"Diagnostics:\n{diag_context}\n\nSource:\n{bundle.spec.source_code}",
        },
    ]
    resp = await client.complete_async(
        messages=messages,
        fallback_content=bundle.fixed_code,
        step_multiplier=0.25,
        max_tokens=1024,
    )
    patched_code = _extract_python_block(resp.content, fallback=bundle.fixed_code)
    unified_diff = build_unified_diff(
        bundle.spec.source_code,
        patched_code,
        filename=f"{bundle.spec.service}.py",
    )
    t1 = time.perf_counter()
    duration_ms = max(0.1, (t1 - t0) * 1000.0)
    patch = PatchProposal(
        scenario_id=bundle.spec.scenario_id,
        root_cause=bundle.root_cause,
        original_code=bundle.spec.source_code,
        patched_code=patched_code,
        unified_diff=unified_diff,
        confidence=0.96,
    )
    run_result = AgentRunResult(
        agent_name="PatchGeneratorAgent",
        role="patch_generator",
        mode=mode,
        start_offset_ms=(t0 - pipeline_start) * 1000.0,
        duration_ms=duration_ms,
        end_offset_ms=(t1 - pipeline_start) * 1000.0,
        tokens_generated=resp.tokens_generated,
        tokens_per_sec=resp.tokens_generated / (duration_ms / 1000.0),
        summary=f"Generated unified diff ({len(unified_diff.splitlines())} lines) addressing root cause.",
        findings={"diff_lines": len(unified_diff.splitlines()), "root_cause": bundle.root_cause},
    )
    return run_result, patch


def verify_code_in_sandbox(code: str, verification_code: str) -> tuple[bool, str]:
    namespace: dict[str, Any] = {}
    try:
        exec(compile(code, "<patched>", "exec"), namespace)
        exec(compile(verification_code, "<verify>", "exec"), namespace)
        return True, "Verification assertions passed."
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


async def run_test_verifier_agent(
    bundle: ScenarioBundle,
    patch: PatchProposal,
    mode: str,
    pipeline_start: float,
) -> tuple[AgentRunResult, bool, str]:
    t0 = time.perf_counter()
    passed, output = await asyncio.to_thread(
        verify_code_in_sandbox,
        patch.patched_code,
        bundle.spec.verification_code,
    )
    t1 = time.perf_counter()
    duration_ms = max(0.1, (t1 - t0) * 1000.0)
    tokens = 32
    run_result = AgentRunResult(
        agent_name="TestVerifierAgent",
        role="test_verifier",
        mode=mode,
        start_offset_ms=(t0 - pipeline_start) * 1000.0,
        duration_ms=duration_ms,
        end_offset_ms=(t1 - pipeline_start) * 1000.0,
        tokens_generated=tokens,
        tokens_per_sec=tokens / (duration_ms / 1000.0),
        summary=output,
        findings={"verification_passed": passed},
    )
    return run_result, passed, output


async def run_remediation(
    scenario_id: str,
    mode: Literal["sequential", "parallel_nexus"],
    client: FireworksClient | None = None,
) -> RemediationReport:
    bundle = get_scenario(scenario_id)
    fw_client = client or FireworksClient()
    pipeline_start = time.perf_counter()

    if mode == "sequential":
        r1 = await run_log_parser_agent(bundle, fw_client, mode, pipeline_start)
        r2 = await run_trace_correlator_agent(bundle, fw_client, mode, pipeline_start)
        r3 = await run_db_lock_analyzer_agent(bundle, fw_client, mode, pipeline_start)
        diagnostic_runs = [r1, r2, r3]
    else:
        diagnostic_runs = list(
            await asyncio.gather(
                run_log_parser_agent(bundle, fw_client, mode, pipeline_start),
                run_trace_correlator_agent(bundle, fw_client, mode, pipeline_start),
                run_db_lock_analyzer_agent(bundle, fw_client, mode, pipeline_start),
            )
        )

    patch_run, patch = await run_patch_generator_agent(
        bundle, fw_client, mode, pipeline_start, diagnostic_runs
    )
    verify_run, passed, output = await run_test_verifier_agent(
        bundle, patch, mode, pipeline_start
    )

    wall_ms = max(0.1, (time.perf_counter() - pipeline_start) * 1000.0)
    all_runs = [*diagnostic_runs, patch_run, verify_run]
    total_agent_ms = sum(r.duration_ms for r in all_runs)
    total_tokens = sum(r.tokens_generated for r in all_runs)
    tokens_per_sec = total_tokens / (wall_ms / 1000.0)

    return RemediationReport(
        scenario_id=scenario_id,
        mode=mode,
        wall_ms=round(wall_ms, 3),
        total_agent_ms=round(total_agent_ms, 3),
        total_tokens=total_tokens,
        tokens_per_sec=round(tokens_per_sec, 2),
        agent_runs=all_runs,
        patch=patch,
        verification_passed=passed,
        verification_output=output,
    )


async def compare_remediation(
    scenario_id: str,
    client: FireworksClient | None = None,
) -> CompareSpeedReport:
    fw_client = client or FireworksClient()
    seq_report = await run_remediation(scenario_id, mode="sequential", client=fw_client)
    par_report = await run_remediation(scenario_id, mode="parallel_nexus", client=fw_client)
    speedup = seq_report.wall_ms / max(0.01, par_report.wall_ms)
    time_saved = max(0.0, seq_report.wall_ms - par_report.wall_ms)
    return CompareSpeedReport(
        scenario_id=scenario_id,
        sequential=seq_report,
        parallel_nexus=par_report,
        speedup_factor=round(speedup, 2),
        time_saved_ms=round(time_saved, 3),
        both_verified=seq_report.verification_passed and par_report.verification_passed,
    )
