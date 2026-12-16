import asyncio
import json
from fastapi.testclient import TestClient

from nexuspatch.agents import compare_remediation, run_remediation, verify_code_in_sandbox
from nexuspatch.api import app
from nexuspatch.fireworks_client import FireworksClient
from nexuspatch.scenarios import SCENARIOS


def test_fireworks_client_live_request_payload_and_headers(monkeypatch):
    monkeypatch.setenv("FIREWORKS_API_KEY", "fw_test_secret_123")
    monkeypatch.setenv("FIREWORKS_MODEL", "accounts/fireworks/models/deepseek-v3p1")
    captured = {}

    def mock_transport(req, timeout_sec):
        captured["url"] = req.full_url
        captured["headers"] = {k.lower(): v for k, v in req.header_items()}
        captured["body"] = json.loads(req.data.decode("utf-8"))
        captured["timeout"] = timeout_sec
        resp_payload = {
            "choices": [{"message": {"content": "root cause isolated"}}],
            "usage": {"completion_tokens": 42},
        }
        return 200, {"Content-Type": "application/json"}, json.dumps(resp_payload).encode("utf-8")

    client = FireworksClient(transport=mock_transport)
    resp = client.complete_sync(
        messages=[{"role": "user", "content": "analyze deadlock"}],
        fallback_content="fallback",
    )

    assert resp.used_live_api is True
    assert resp.content == "root cause isolated"
    assert resp.tokens_generated == 42
    assert captured["url"] == "https://api.fireworks.ai/inference/v1/chat/completions"
    assert captured["headers"]["authorization"] == "Bearer fw_test_secret_123"
    assert captured["headers"]["content-type"] == "application/json"
    assert captured["body"]["model"] == "accounts/fireworks/models/deepseek-v3p1"
    assert captured["body"]["messages"] == [{"role": "user", "content": "analyze deadlock"}]


def test_fireworks_client_offline_deterministic(monkeypatch):
    monkeypatch.delenv("FIREWORKS_API_KEY", raising=False)
    monkeypatch.delenv("SUBQ_API_KEY", raising=False)
    client = FireworksClient(simulated_step_ms=5.0)
    assert client.has_live_key is False

    resp = asyncio.run(
        client.complete_async(
            messages=[{"role": "user", "content": "hello"}],
            fallback_content="deterministic offline output",
        )
    )
    assert resp.used_live_api is False
    assert resp.content == "deterministic offline output"
    assert resp.tokens_generated >= 24


def test_all_six_scenarios_verify_after_patch():
    assert len(SCENARIOS) == 6
    client = FireworksClient(simulated_step_ms=5.0, force_offline=True)

    for scenario_id, bundle in SCENARIOS.items():
        pre_ok, _ = verify_code_in_sandbox(
            bundle.spec.source_code,
            bundle.spec.verification_code,
        )
        assert pre_ok is False, f"Expected unpatched {scenario_id} to fail verification"

        report = asyncio.run(
            run_remediation(scenario_id, mode="parallel_nexus", client=client)
        )
        assert report.verification_passed is True, f"{scenario_id} failed: {report.verification_output}"
        assert "--- a/" in report.patch.unified_diff
        assert "+++ b/" in report.patch.unified_diff
        assert report.total_tokens > 0


def test_parallel_nexus_speedup_over_sequential():
    client = FireworksClient(simulated_step_ms=20.0, force_offline=True)
    compare = asyncio.run(compare_remediation("inc-001-db-deadlock", client=client))

    assert compare.both_verified is True
    assert compare.parallel_nexus.wall_ms < compare.sequential.wall_ms * 0.5
    assert compare.speedup_factor > 2.0
    assert len(compare.parallel_nexus.agent_runs) == 5


def test_api_health_and_scenarios_endpoints():
    client = TestClient(app)

    root_res = client.get("/")
    assert root_res.status_code == 200
    assert "nexus-patch" in root_res.text

    health_res = client.get("/health")
    assert health_res.status_code == 200
    health_data = health_res.json()
    assert health_data["status"] == "ok"
    assert health_data["service"] == "nexus-patch"

    scenarios_res = client.get("/v1/scenarios")
    assert scenarios_res.status_code == 200
    scenarios_data = scenarios_res.json()
    assert len(scenarios_data) == 6


def test_api_remediate_compare_endpoint():
    client = TestClient(app)
    res = client.post(
        "/v1/remediate/compare",
        json={"scenario_id": "inc-002-pool-exhaustion", "simulated_step_ms": 15.0},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["scenario_id"] == "inc-002-pool-exhaustion"
    assert data["both_verified"] is True
    assert data["speedup_factor"] > 1.8
    assert data["parallel_nexus"]["wall_ms"] < data["sequential"]["wall_ms"] * 0.55


def test_api_remediate_compare_unknown_scenario_404():
    client = TestClient(app)
    res = client.post(
        "/v1/remediate/compare",
        json={"scenario_id": "inc-999-missing", "simulated_step_ms": 10.0},
    )
    assert res.status_code == 404
