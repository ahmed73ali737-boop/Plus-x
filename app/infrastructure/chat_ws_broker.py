"""In-process real-time pub-sub broker for authenticated tenant chat WebSockets.

All message delivery stays tenant- and room-scoped inside the local runtime.
HTTP persistence remains the single source of truth; WebSocket frames act as
low-latency notifications with graceful HTTP polling fallback.
"""
from __future__ import annotations

import asyncio
from collections import defaultdict
import threading


class ChatRoomBroker:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: dict[tuple[str, str], set[tuple[asyncio.AbstractEventLoop, asyncio.Queue]]] = defaultdict(set)

    def subscribe(self, tenant_id: str, room_id: str) -> tuple[asyncio.AbstractEventLoop, asyncio.Queue]:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue(maxsize=64)
        entry = (loop, queue)
        with self._lock:
            self._subscribers[(tenant_id, room_id)].add(entry)
        return entry

    def unsubscribe(self, tenant_id: str, room_id: str, entry: tuple[asyncio.AbstractEventLoop, asyncio.Queue]) -> None:
        key = (tenant_id, room_id)
        with self._lock:
            subs = self._subscribers.get(key)
            if subs:
                subs.discard(entry)
                if not subs:
                    self._subscribers.pop(key, None)

    def publish(self, tenant_id: str, room_id: str, event: dict) -> int:
        key = (tenant_id, room_id)
        with self._lock:
            targets = list(self._subscribers.get(key, ()))
        delivered = 0
        for loop, queue in targets:
            if loop.is_closed():
                continue
            try:
                loop.call_soon_threadsafe(self._enqueue, queue, event)
                delivered += 1
            except RuntimeError:
                pass
        return delivered

    @staticmethod
    def _enqueue(queue: asyncio.Queue, event: dict) -> None:
        if queue.full():
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            pass
