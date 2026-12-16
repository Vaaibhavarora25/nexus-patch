import asyncio
from nexuspatch.agents import compare_remediation
from nexuspatch.fireworks_client import FireworksClient
from nexuspatch.scenarios import list_scenarios


async def run_benchmark(simulated_step_ms: float = 20.0) -> None:
    client = FireworksClient(simulated_step_ms=simulated_step_ms, force_offline=True)
    scenarios = list_scenarios()

    seq_times: list[float] = []
    par_times: list[float] = []
    valid_patches = 0
    verified_passes = 0

    print(f"{'SCENARIO':<30} {'SEQ(ms)':>10} {'PAR(ms)':>10} {'SPEEDUP':>9} {'PATCH':>7} {'VERIFY':>8}")
    print("-" * 80)

    for spec in scenarios:
        report = await compare_remediation(spec.scenario_id, client=client)
        seq_ms = report.sequential.wall_ms
        par_ms = report.parallel_nexus.wall_ms
        patch_ok = bool(report.parallel_nexus.patch.unified_diff.strip())
        verify_ok = report.both_verified

        seq_times.append(seq_ms)
        par_times.append(par_ms)
        if patch_ok:
            valid_patches += 1
        if verify_ok:
            verified_passes += 1

        print(
            f"{spec.scenario_id:<30} {seq_ms:>10.2f} {par_ms:>10.2f} "
            f"{report.speedup_factor:>8.2f}x {str(patch_ok):>7} {str(verify_ok):>8}"
        )

    avg_seq = sum(seq_times) / len(seq_times)
    avg_par = sum(par_times) / len(par_times)
    avg_speedup = avg_seq / max(0.01, avg_par)
    patch_rate = (valid_patches / len(scenarios)) * 100.0
    verify_rate = (verified_passes / len(scenarios)) * 100.0

    print("-" * 80)
    print(
        f"AVG Sequential: {avg_seq:.2f} ms | AVG Parallel Nexus: {avg_par:.2f} ms | "
        f"AVG Speedup: {avg_speedup:.2f}x | Patch Valid: {patch_rate:.1f}% | "
        f"Verified: {verify_rate:.1f}%"
    )


if __name__ == "__main__":
    asyncio.run(run_benchmark())
