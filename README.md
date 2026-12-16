# nexus-patch

Parallel open-weight coding and remediation agent runner built with Python 3.11 and FastAPI for the Fireworks Ultra-fast Buildathon.

## Architecture

`nexus-patch` compares two execution topologies across five specialized agents:

1. `LogParserAgent`: Extracts exception signatures, failing symbols, and error lines.
2. `TraceCorrelatorAgent`: Maps call paths and shared state mutations in source code.
3. `DBLockAnalyzerAgent`: Inspects lock contention, pool leaks, query counts, and race telemetry.
4. `PatchGeneratorAgent`: Synthesizes patched Python code and a unified diff from diagnostic findings.
5. `TestVerifierAgent`: Executes the patched code against an isolated verification test suite.

In `sequential` mode, all five agents run one after another. In `parallel_nexus` mode, the three diagnostic agents (`LogParserAgent`, `TraceCorrelatorAgent`, `DBLockAnalyzerAgent`) execute concurrently via `asyncio.gather`, merge state into `PatchGeneratorAgent`, and verify the resulting patch in `TestVerifierAgent`.

## Quickstart

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Run tests:

```bash
pytest -v
```

Run the benchmark across all 6 incident scenarios:

```bash
PYTHONPATH=src python eval/speedup_bench.py
```

Start the API server and dark-mode console:

```bash
PYTHONPATH=src uvicorn nexuspatch.api:app --reload
```

Open `http://127.0.0.1:8000/` in a browser.

## Fireworks Inference Configuration

By default, `nexus-patch` runs deterministically offline with zero API keys required. To route agent inference through Fireworks AI:

```bash
export FIREWORKS_API_KEY="your_api_key_here"
export FIREWORKS_MODEL="accounts/fireworks/models/deepseek-v3p1"
```
