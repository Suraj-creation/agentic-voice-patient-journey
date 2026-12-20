import asyncio

from app.modules.notifications import scheduler


def test_poll_loop_stops_when_cancelled(monkeypatch) -> None:
    monkeypatch.setattr(scheduler, "run_scheduled_maintenance", lambda: None)

    async def run() -> None:
        task = asyncio.create_task(scheduler.notification_poll_loop(interval_seconds=60))
        await asyncio.sleep(0.05)
        task.cancel()
        try:
            await asyncio.wait_for(task, timeout=2)
        except asyncio.CancelledError:
            return
        raise AssertionError("loop swallowed cancellation")

    asyncio.run(run())
