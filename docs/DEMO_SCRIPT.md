# Demo Script: nexus-patch

## 1. Verify Environment and Tests

Run the test suite to confirm offline determinism, HTTP client payload formatting, and all 6 incident verifications:

```bash
pytest -v
```

## 2. Run Multi-Scenario Speedup Benchmark

Execute the benchmark script across all 6 production incident scenarios:

```bash
PYTHONPATH=src python eval/speedup_bench.py
```

Expected output: `parallel_nexus` achieves greater than 2.0x speedup over `sequential` with 100% patch validity and 100% verification pass rate.

## 3. Launch Interactive Console

Start the FastAPI server:

```bash
PYTHONPATH=src uvicorn nexuspatch.api:app --port 8000
```

Navigate to `http://127.0.0.1:8000/`:

1. Select any incident scenario from the dropdown (for example, `inc-001-db-deadlock`).
2. Click `Run Compare` to execute both `sequential` and `parallel_nexus` pipelines.
3. Inspect the wall-clock bar chart, per-agent lane timings showing concurrent diagnostic fan-out, the generated unified diff, and the sandbox test verification verdict.
