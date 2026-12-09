"""Compare asyncio concurrency, semaphore limits, failures, and blocking sleeps."""

import asyncio
import time
from dataclasses import dataclass


TASK_COUNT = 20
CONCURRENCY_LIMIT = 5
DELAY_SECONDS = 0.3
FAILING_TASK = 3


@dataclass
class RunStats:
    active: int = 0
    peak: int = 0


async def fake_fetch(
    task_id: int,
    semaphore: asyncio.Semaphore,
    stats: RunStats,
    *,
    blocking_task: int | None = None,
) -> str:
    async with semaphore:
        stats.active += 1
        stats.peak = max(stats.peak, stats.active)
        try:
            if task_id == blocking_task:
                time.sleep(DELAY_SECONDS)
            else:
                await asyncio.sleep(DELAY_SECONDS)

            if task_id == FAILING_TASK:
                raise RuntimeError(f"fake fetch {task_id} failed")
            return f"result-{task_id}"
        finally:
            stats.active -= 1


async def run_batch(label: str, limit: int, *, blocking_task: int | None = None) -> None:
    stats = RunStats()
    semaphore = asyncio.Semaphore(limit)
    tasks = [
        fake_fetch(task_id, semaphore, stats, blocking_task=blocking_task)
        for task_id in range(1, TASK_COUNT + 1)
    ]

    started = time.perf_counter()
    results = await asyncio.gather(*tasks, return_exceptions=True)
    elapsed = time.perf_counter() - started

    errors = [result for result in results if isinstance(result, Exception)]
    successes = len(results) - len(errors)
    print(
        f"{label}: {elapsed:.2f}s; peak={stats.peak}; "
        f"successes={successes}; errors={len(errors)}"
    )
    for error in errors:
        print(f"  {type(error).__name__}: {error}")


async def main() -> None:
    await run_batch("uncapped", TASK_COUNT)
    await run_batch("capped at 5", CONCURRENCY_LIMIT)
    await run_batch("uncapped with task 3 using time.sleep", TASK_COUNT, blocking_task=FAILING_TASK)


if __name__ == "__main__":
    asyncio.run(main())
