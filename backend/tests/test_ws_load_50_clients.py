"""50-client simultaneous WebSocket load, latency, ordering & reconnect replay test."""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import sys
import time
from pathlib import Path

from services.ws_manager import MatchWebSocketManager

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["SECRET_KEY"] = "test-only-krikbuzz-wsload-secret-min-32-chars!!"
os.environ["ENVIRONMENT"] = "development"
os.environ["DEMO_SIMULATOR_ENABLED"] = "false"


class _LoadClientSocket:
    """In-memory WebSocket double capturing exact delivery timestamp and payload order."""

    def __init__(self, client_id: int) -> None:
        self.client_id = client_id
        self.received: list[tuple[int, float]] = []
        self.closed_code: int | None = None
        self.disconnected = False

    async def send_text(self, raw: str) -> None:
        if self.disconnected:
            raise RuntimeError("Client disconnected")
        data = json.loads(raw)
        if data.get("type") == "ball":
            self.received.append((int(data["seq"]), time.perf_counter()))

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed_code = code
        self.disconnected = True


async def _drain_loop(sub) -> None:
    while True:
        event = await sub.queue.get()
        if event is None:
            break
        await sub.send_event(event)


async def test_50_simultaneous_clients_latency_ordering_duplicates_and_reconnect():
    num_clients = 50
    num_balls = 25
    match_id = 999
    mgr = MatchWebSocketManager(max_queue_size=256)

    # Connect 50 simultaneous clients
    sockets = [_LoadClientSocket(i) for i in range(num_clients)]
    subs = [mgr.subscribe(match_id, ws, since=0) for ws in sockets]
    drainers = [asyncio.create_task(_drain_loop(sub)) for sub in subs]
    assert mgr.get_connection_count(match_id) == num_clients

    # Track send timestamps per ball seq to compute exact live fan-out latency
    send_times: dict[int, float] = {}
    persisted_balls: list[dict] = []

    # Disconnect clients 45..49 midway (after seq 10) to verify disconnect cleanup + reconnect replay
    disconnect_ids = {45, 46, 47, 48, 49}
    failures = 0

    t_start = time.perf_counter()
    for seq in range(1, num_balls + 1):
        event = {"type": "ball", "seq": seq, "runs": seq % 7, "inning": 1}
        persisted_balls.append(event)
        send_times[seq] = time.perf_counter()
        await mgr.broadcast_match(match_id, event)
        # Inject duplicate seq AND stale out-of-order seq — must NEVER duplicate or regress
        await mgr.broadcast_match(match_id, event)
        if seq > 2:
            await mgr.broadcast_match(match_id, {"type": "ball", "seq": seq - 2, "runs": 0, "inning": 1})

        if seq == 10:
            await asyncio.sleep(0.02)
            for idx in disconnect_ids:
                sockets[idx].disconnected = True
                mgr.unsubscribe(match_id, subs[idx])
                await subs[idx].queue.put(None)
            assert mgr.get_connection_count(match_id) == num_clients - len(disconnect_ids)

    # Allow queues to finish draining
    await asyncio.sleep(0.05)
    for idx in range(num_clients):
        if idx not in disconnect_ids:
            await subs[idx].queue.put(None)
    await asyncio.gather(*drainers, return_exceptions=True)
    elapsed = time.perf_counter() - t_start

    # Reconnect the 5 disconnected clients using zero-gap replay (subscribe -> replay -> drain)
    replay_ok = 0
    for idx in disconnect_ids:
        last_seen = max((s for s, _ in sockets[idx].received), default=0)
        ws_re = _LoadClientSocket(idx)
        sub_re = mgr.subscribe(match_id, ws_re, since=last_seen)
        # 1. Replay missed persisted balls strictly > since
        for b in persisted_balls:
            if b["seq"] > last_seen:
                await sub_re.send_event(b)
        # 2. Live ball arriving during/after reconnect
        live_after = {"type": "ball", "seq": num_balls + 1, "runs": 4, "inning": 1}
        await mgr.broadcast_match(match_id, live_after)
        # 3. Drain live queue (dedupes anything <= last_sent_seq)
        while not sub_re.queue.empty():
            await sub_re.send_event(sub_re.queue.get_nowait())
        mgr.unsubscribe(match_id, sub_re)

        re_seqs = [s for s, _ in ws_re.received]
        expected_missed = list(range(last_seen + 1, num_balls + 2))
        assert re_seqs == expected_missed, f"Client {idx} replay mismatch: {re_seqs} != {expected_missed}"
        replay_ok += 1

    # Verify all 45 continuously connected clients received EXACTLY 1..25 with zero gaps/duplicates
    latencies_ms: list[float] = []
    expected_full = list(range(1, num_balls + 1))
    for idx in range(num_clients):
        if idx in disconnect_ids:
            continue
        seqs = [s for s, _ in sockets[idx].received]
        if seqs != expected_full:
            failures += 1
        for seq, recv_t in sockets[idx].received:
            latencies_ms.append((recv_t - send_times[seq]) * 1000.0)

    p50 = statistics.median(latencies_ms)
    p95 = sorted(latencies_ms)[int(len(latencies_ms) * 0.95) - 1]
    max_lat = max(latencies_ms)
    throughput = len(latencies_ms) / max(elapsed, 0.001)

    print(
        f"\n[WS-LOAD-50] clients={num_clients} balls={num_balls} deliveries={len(latencies_ms)} "
        f"failures={failures} replay_ok={replay_ok}/{len(disconnect_ids)} "
        f"p50={p50:.2f}ms p95={p95:.2f}ms max={max_lat:.2f}ms throughput={throughput:.0f} ev/s"
    )
    # Clean up remaining 45 connected clients and verify zero dangling subscriptions
    for idx in range(num_clients):
        if idx not in disconnect_ids:
            mgr.unsubscribe(match_id, subs[idx])

    assert failures == 0
    assert replay_ok == len(disconnect_ids)
    assert max_lat < 1000.0
    assert mgr.get_connection_count(match_id) == 0
