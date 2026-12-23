"""
tg_ping_test.py - speed test: channel post -> fixed DM to TARGET (no AI)
    pip install telethon cryptg
Stop with Ctrl+C (in Colab: the stop button).
"""
import asyncio
import os
import re
import time

from telethon import TelegramClient, events
from telethon.errors import FloodWaitError
from telethon.sessions import StringSession
from telethon.tl.types import PeerChannel


def peer(v):
    v = (v or "").strip()
    return int(v) if re.fullmatch(r"-?\d+", v) else (v or None)


def secret(name):
    value = (os.environ.get(name) or "").strip()
    if not value:
        raise SystemExit(f"Secret missing: {name}")
    return value


# All private values come from secrets (environment variables).
API_ID = int(secret("API_ID"))
API_HASH = secret("API_HASH")
SESSION_STRING = secret("SESSION_STRING")
CHANNEL = peer(secret("CHANNEL"))
TARGET = peer(secret("TARGET"))
POLL_INTERVAL = float(os.environ.get("POLL_INTERVAL", "1.0"))  # 0 = events only
REPLY = os.environ.get("REPLY", "test")


async def main():
    client = TelegramClient(StringSession(SESSION_STRING), API_ID, API_HASH)
    await client.connect()
    if not await client.is_user_authorized():
        raise SystemExit("SESSION_STRING is invalid or expired: create a new one")
    await client.get_dialogs()

    ch = CHANNEL
    if isinstance(ch, int) and ch > 0:
        ch = PeerChannel(ch)
    channel = await client.get_input_entity(ch)
    target = await client.get_input_entity(TARGET)

    last = await client.get_messages(channel, limit=1)
    last_id = last[0].id if last else 0
    seen = set()

    async def handle(msg, via):
        if msg.id <= last_id_at_start or msg.id in seen or msg.action:
            return
        seen.add(msg.id)
        lag = time.time() - msg.date.timestamp()
        t0 = time.perf_counter()
        try:
            await client.send_message(target, f"{REPLY} #{msg.id}")
        except Exception as e:
            print(f"[SEND] failed: {e!r}")
            return
        send = time.perf_counter() - t0
        print(f"[TEST] post #{msg.id} via={via} | lag={lag:.1f}s | send={send:.2f}s")

    last_id_at_start = last_id

    @client.on(events.NewMessage(chats=channel))
    async def on_post(event):
        await handle(event.message, "event")

    print(f"[START] dc={client.session.dc_id} - waiting for a new post")

    async def poller():
        nonlocal last_id
        while True:
            await asyncio.sleep(POLL_INTERVAL)
            try:
                msgs = await client.get_messages(channel, limit=3, min_id=last_id)
            except FloodWaitError as e:
                print(f"[POLL] flood wait {e.seconds}s")
                await asyncio.sleep(e.seconds + 1)
                continue
            except Exception as e:
                print(f"[POLL] error: {e!r}")
                continue
            for m in sorted(msgs, key=lambda x: x.id):
                await handle(m, "poll")
                last_id = max(last_id, m.id)

    task = asyncio.create_task(poller()) if POLL_INTERVAL > 0 else None
    try:
        await client.run_until_disconnected()
    finally:
        if task:
            task.cancel()


asyncio.run(main())
