"""Reproducible load check for UniBridge, through the web origin (the Next.js proxy).

Run it only against a disposable database with rate limiting off (the E2E servers do both):

    E2E_DATABASE_URL=postgresql+asyncpg://unibridge:unibridge@localhost:5432/unibridge_load_e2e \\
      E2E_API_PORT=8201 E2E_WEB_PORT=3300 E2E_SKIP_BUILD=1 bash frontend/e2e/start-api.sh &
    (same variables) bash frontend/e2e/start-web.sh &
    backend/.venv/bin/python backend/tools/load_test.py --base http://localhost:3300 \\
      --api-pid "$(pgrep -f 'app --host 127.0.0.1 --port 8201')"

Workloads (each for --seconds, at each --concurrency):
  * browse:  a signed-out visitor: home, directory, search, a university, questions;
  * member:  a signed-in member's polling and dashboard data (demo accounts, local only);
  * login:   concurrent sign-ins (Argon2 hashing: CPU and memory heavy).

Prints a table of requests/second, error rate and latency percentiles, and the API process's peak
resident memory (with --api-pid). Never point it at a real deployment: it signs in demo accounts
and generates sustained load.
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import subprocess
import time
from dataclasses import dataclass, field

import httpx

DEMO_PASSWORD = "demo-password-123"  # noqa: S105 - local demo accounts (seed --demo)
DEMO_ACCOUNTS = [
    "demo.maya@example.com",
    "demo.jordan@example.com",
    "demo.priya@example.com",
    "demo.sam@example.com",
]
BROWSE = [
    "/",
    "/universities",
    "/api/v1/universities?q=texas&limit=20&sort=relevance",
    "/universities/ut-dallas",
    "/api/v1/universities/ut-dallas",
    "/questions",
    "/api/v1/questions?limit=20&offset=0",
]
MEMBER = [
    "/api/v1/auth/me",
    "/api/v1/notifications/unread-count",
    "/api/v1/conversations/unread-count",
    "/api/v1/students/recommendations?limit=24",
    "/api/v1/conversations",
    "/api/v1/notifications?limit=20",
    "/dashboard",
]


@dataclass
class Result:
    latencies: list[float] = field(default_factory=list)
    errors: dict[str, int] = field(default_factory=dict)

    def record(self, started: float, outcome: str | None) -> None:
        self.latencies.append(time.perf_counter() - started)
        if outcome:
            self.errors[outcome] = self.errors.get(outcome, 0) + 1


async def _get(client: httpx.AsyncClient, path: str, result: Result) -> None:
    started = time.perf_counter()
    try:
        response = await client.get(path)
        result.record(started, None if response.status_code < 400 else str(response.status_code))
    except httpx.HTTPError as exc:
        result.record(started, type(exc).__name__)


async def _login(client: httpx.AsyncClient, email: str, base: str, result: Result) -> bool:
    started = time.perf_counter()
    try:
        response = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": DEMO_PASSWORD},
            headers={"Origin": base},
        )
        result.record(started, None if response.status_code == 200 else str(response.status_code))
        return response.status_code == 200
    except httpx.HTTPError as exc:
        result.record(started, type(exc).__name__)
        return False


async def _user(kind: str, n: int, base: str, deadline: float, result: Result) -> None:
    async with httpx.AsyncClient(base_url=base, timeout=30, follow_redirects=False) as client:
        email = DEMO_ACCOUNTS[n % len(DEMO_ACCOUNTS)]
        if kind == "member" and not await _login(client, email, base, Result()):
            result.record(time.perf_counter(), "setup_login_failed")
            return
        i = n
        while time.perf_counter() < deadline:
            if kind == "login":
                client.cookies.clear()
                await _login(client, email, base, result)
            else:
                paths = BROWSE if kind == "browse" else MEMBER
                await _get(client, paths[i % len(paths)], result)
            i += 1


def _rss_mib(pid: int) -> float:
    """Resident memory of the API process and its children (uvicorn workers), MiB."""
    # Fixed binaries and integer arguments only: nothing here comes from outside input.
    pgrep = ["/usr/bin/pgrep", "-P", str(pid)]
    children = subprocess.run(pgrep, capture_output=True, text=True)  # noqa: S603
    ps = ["/bin/ps", "-o", "rss=", "-p", ",".join([str(pid), *children.stdout.split()])]
    out = subprocess.run(ps, capture_output=True, text=True)  # noqa: S603
    return sum(int(x) for x in out.stdout.split()) / 1024


async def _sample_memory(pid: int | None, stop: asyncio.Event, peaks: list[float]) -> None:
    while pid and not stop.is_set():
        peaks.append(_rss_mib(pid))
        await asyncio.sleep(0.25)


async def run(kind: str, concurrency: int, seconds: float, base: str, pid: int | None) -> str:
    result = Result()
    stop = asyncio.Event()
    peaks: list[float] = []
    sampler = asyncio.create_task(_sample_memory(pid, stop, peaks))
    started = time.perf_counter()
    deadline = started + seconds
    await asyncio.gather(*(_user(kind, n, base, deadline, result) for n in range(concurrency)))
    elapsed = time.perf_counter() - started
    stop.set()
    await sampler
    lat = sorted(result.latencies)
    count = len(lat)
    if not count:
        return f"{kind:<7}{concurrency:>5}  no requests completed"

    def pct(p: float) -> float:
        return lat[min(count - 1, int(p * count))] * 1000

    failed = sum(result.errors.values())
    memory = f"{max(peaks):7.0f}" if peaks else "      -"
    errors = ", ".join(f"{k} x{v}" for k, v in sorted(result.errors.items())) or "-"
    return (
        f"{kind:<7}{concurrency:>5}{count / elapsed:>9.1f}{100 * failed / count:>8.2f}%"
        f"{pct(0.5):>9.0f}{pct(0.95):>9.0f}{pct(0.99):>9.0f}"
        f"{statistics.mean(lat) * 1000:>9.0f}{memory}   {errors}"
    )


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--base", default="http://localhost:3300")
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--concurrency", default="10,50,100")
    parser.add_argument("--workloads", default="browse,member,login")
    parser.add_argument("--api-pid", type=int, default=None)
    args = parser.parse_args()
    levels = [int(x) for x in args.concurrency.split(",")]
    header = "load    users    req/s  errors   p50 ms   p95 ms   p99 ms  mean ms  API MiB"
    print(header)
    for kind in args.workloads.split(","):
        for level in levels:
            line = await run(kind, level, args.seconds, args.base.rstrip("/"), args.api_pid)
            print(line, flush=True)


if __name__ == "__main__":
    asyncio.run(main())
