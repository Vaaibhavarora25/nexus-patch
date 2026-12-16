from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from nexuspatch.agents import compare_remediation
from nexuspatch.fireworks_client import FireworksClient
from nexuspatch.models import CompareSpeedReport, IncidentSpec
from nexuspatch.scenarios import list_scenarios

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="nexus-patch",
    version="0.1.0",
    description="Parallel open-weight coding and remediation agents.",
)


class CompareRequest(BaseModel):
    scenario_id: str = "inc-001-db-deadlock"
    simulated_step_ms: float = Field(default=25.0, ge=5.0, le=500.0)


@app.get("/", include_in_schema=False)
def serve_console() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health() -> dict[str, str]:
    client = FireworksClient()
    return {
        "status": "ok",
        "service": "nexus-patch",
        "mode": "live" if client.has_live_key else "offline",
        "model": client.model,
    }


@app.get("/v1/scenarios", response_model=list[IncidentSpec])
def get_scenarios() -> list[IncidentSpec]:
    return list_scenarios()


@app.post("/v1/remediate/compare", response_model=CompareSpeedReport)
async def remediate_compare(payload: CompareRequest) -> CompareSpeedReport:
    client = FireworksClient(simulated_step_ms=payload.simulated_step_ms)
    try:
        return await compare_remediation(payload.scenario_id, client=client)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
