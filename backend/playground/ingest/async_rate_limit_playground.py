"""Demonstrate semaphore limits and retrying an overloaded async mock API."""

import asyncio
import time
from dataclasses import dataclass

import httpx


ITEM_COUNT = 100
SERVER_LIMIT = 10
RETRY_AFTER_SECONDS = 0.06
MOCK_LATENCY_SECONDS = 0.01
MAX_ATTEMPTS = 20
BASE_URL = "https://mock.atlas"


class RateLimitMockTransport(httpx.AsyncBaseTransport):
    """In-process API mock that rate-limits requests above its concurrency limit."""

    def __init__(self, server_limit: int = SERVER_LIMIT) -> None:
        self.server_limit = server_limit
        self.in_flight = 0
        self.peak_in_flight = 0
        self.rate_limited = 0
        self._lock = asyncio.Lock()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        async with self._lock:
            self.in_flight += 1
            current_in_flight = self.in_flight
            self.peak_in_flight = max(self.peak_in_flight, current_in_flight)
            rate_limited = current_in_flight > self.server_limit
            if rate_limited:
                self.rate_limited += 1

        try:
            await asyncio.sleep(MOCK_LATENCY_SECONDS)
            if rate_limited:
                return httpx.Response(
                    429,
                    headers={"Retry-After": str(RETRY_AFTER_SECONDS)},
                    request=request,
                )

            if request.method != "GET" or not request.url.path.startswith("/items/"):
                return httpx.Response(404, request=request)
            try:
                item_id = int(request.url.path.rsplit("/", maxsplit=1)[-1])
            except ValueError:
                return httpx.Response(404, request=request)
            if not 1 <= item_id <= ITEM_COUNT:
                return httpx.Response(404, request=request)
            return httpx.Response(
                200,
                json={"id": item_id, "value": f"item-{item_id}"},
                request=request,
            )
        finally:
            async with self._lock:
                self.in_flight -= 1


@dataclass
class RetryStats:
    retries: int = 0


async def fetch_once(
    client: httpx.AsyncClient,
    semaphore: asyncio.Semaphore,
    item_id: int,
) -> httpx.Response:
    async with semaphore:
        return await client.get(f"/items/{item_id}")


async def aget_with_retry(
    client: httpx.AsyncClient,
    semaphore: asyncio.Semaphore,
    item_id: int,
    retry_stats: RetryStats,
) -> dict[str, int | str]:
    path = f"/items/{item_id}"
    for attempt in range(1, MAX_ATTEMPTS + 1):
        async with semaphore:
            response = await client.get(path)

        if response.status_code != 429:
            response.raise_for_status()
            body = response.json()
            if not isinstance(body, dict):
                raise ValueError(f"Expected a JSON object for {path}")
            return body

        if attempt == MAX_ATTEMPTS:
            response.raise_for_status()
        retry_stats.retries += 1
        retry_after = response.headers.get("Retry-After")
        if retry_after is None:
            delay = RETRY_AFTER_SECONDS
        else:
            try:
                delay = max(0.0, float(retry_after))
            except ValueError as error:
                raise ValueError(f"Invalid Retry-After header: {retry_after!r}") from error

        # Release the semaphore before sleeping so retries do not occupy a slot.
        await asyncio.sleep(delay)

    raise RuntimeError(f"Retry loop ended without a response for {path}")


async def run_without_retries(
    semaphore_limit: int,
) -> tuple[int, int, float, RateLimitMockTransport]:
    transport = RateLimitMockTransport()
    semaphore = asyncio.Semaphore(semaphore_limit)
    async with httpx.AsyncClient(
        transport=transport,
        base_url=BASE_URL,
        timeout=5.0,
    ) as client:
        started = time.perf_counter()
        responses = await asyncio.gather(
            *(fetch_once(client, semaphore, item_id) for item_id in range(1, ITEM_COUNT + 1))
        )
        elapsed = time.perf_counter() - started

    successes = sum(response.status_code == 200 for response in responses)
    rate_limits = sum(response.status_code == 429 for response in responses)
    return successes, rate_limits, elapsed, transport


async def run_with_retries(
    semaphore_limit: int,
) -> tuple[
    list[dict[str, int | str]],
    float,
    RateLimitMockTransport,
    RetryStats,
]:
    transport = RateLimitMockTransport()
    semaphore = asyncio.Semaphore(semaphore_limit)
    retry_stats = RetryStats()
    async with httpx.AsyncClient(
        transport=transport,
        base_url=BASE_URL,
        timeout=5.0,
    ) as client:
        started = time.perf_counter()
        items = await asyncio.gather(
            *(
                aget_with_retry(client, semaphore, item_id, retry_stats)
                for item_id in range(1, ITEM_COUNT + 1)
            )
        )
        elapsed = time.perf_counter() - started
    return items, elapsed, transport, retry_stats


async def main() -> None:
    successes, rate_limits, elapsed, transport = await run_without_retries(10)
    print(
        f"cap 10: {successes}/{ITEM_COUNT} fetched, {rate_limits} 429s, "
        f"peak in-flight={transport.peak_in_flight}, {elapsed:.2f}s"
    )
    if successes != ITEM_COUNT or rate_limits != 0:
        raise RuntimeError("The cap-10 run should fetch every item without rate limits")

    successes, rate_limits, elapsed, transport = await run_without_retries(20)
    print(
        f"cap 20 without retry: {successes}/{ITEM_COUNT} fetched, {rate_limits} 429s, "
        f"peak in-flight={transport.peak_in_flight}, {elapsed:.2f}s"
    )
    if rate_limits == 0:
        raise RuntimeError("The cap-20 run should trigger the mock rate limit")

    items, elapsed, transport, retry_stats = await run_with_retries(20)
    print(
        f"cap 20 with aget_with_retry: {len(items)}/{ITEM_COUNT} fetched, "
        f"{retry_stats.retries} retries, {transport.rate_limited} 429s, "
        f"peak in-flight={transport.peak_in_flight}, {elapsed:.2f}s"
    )
    if len(items) != ITEM_COUNT:
        raise RuntimeError(f"Expected {ITEM_COUNT} items after retries, got {len(items)}")


if __name__ == "__main__":
    asyncio.run(main())
