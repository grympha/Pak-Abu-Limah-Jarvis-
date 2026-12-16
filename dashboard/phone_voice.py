"""dashboard/phone_voice.py - PAK ABU: Limah's spoken reply, sent to the phone.

The phone page opens /ws/phone-audio when the user taps the mic and streams
16 kHz PCM up it. This sends the assistant's reply (24 kHz, 16-bit mono PCM,
exactly as Gemini Live returns it) back down the same socket, so the user
hears her on the phone as well as on the PC.

    push(pcm)   from the voice loop, any thread: queue a chunk for every phone
    flush()     she was interrupted: drop what is queued, tell phones to stop
    serve(ws)   one per connected phone: writes its queue to the socket

Audio is dropped rather than queued without end: a phone on a bad link falls
behind by at most `maxsize` chunks, never by minutes.
"""
from __future__ import annotations

import asyncio
import threading

FLUSH = {"type": "flush"}


class PhoneVoice:
    def __init__(self, maxsize: int = 400):
        self._maxsize = maxsize
        self._queues: dict = {}
        self._loop: asyncio.AbstractEventLoop | None = None

    @property
    def active(self) -> bool:
        return bool(self._queues)

    # ── from the voice loop ──────────────────────────────────────────────────
    def _call(self, fn, *args) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            fn(*args)
        else:
            try:
                loop.call_soon_threadsafe(fn, *args)
            except RuntimeError:
                pass                                   # loop closing

    def push(self, pcm: bytes) -> None:
        if pcm and self._queues:
            self._call(self._put_all, bytes(pcm))

    def flush(self) -> None:
        if self._queues:
            self._call(self._flush_all)

    def _put_all(self, item) -> None:
        for q in list(self._queues.values()):
            try:
                q.put_nowait(item)
            except asyncio.QueueFull:
                pass                                   # phone fell behind: drop

    def _flush_all(self) -> None:
        for q in list(self._queues.values()):
            while not q.empty():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    break
            try:
                q.put_nowait(FLUSH)
            except asyncio.QueueFull:
                pass

    # ── one per phone ────────────────────────────────────────────────────────
    async def serve(self, ws) -> None:
        self._loop = asyncio.get_running_loop()
        q: asyncio.Queue = asyncio.Queue(maxsize=self._maxsize)
        self._queues[ws] = q
        try:
            while True:
                item = await q.get()
                if isinstance(item, dict):
                    await ws.send_json(item)
                else:
                    await ws.send_bytes(item)
        except asyncio.CancelledError:
            raise
        except Exception:
            pass                                       # phone gone
        finally:
            self._queues.pop(ws, None)
