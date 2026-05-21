from celery import Celery
from app.core.config import get_settings

settings = get_settings()

app = Celery(
    "trading_bot",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=[
        "app.workers.strategy_worker",
        "app.workers.data_worker",
        "app.workers.beat_tasks",
        "app.workers.trade_monitor",
        "app.workers.kite_ticker_worker",
    ],
)

app.conf.update(
    task_routes={
        "app.workers.strategy_worker.*": {"queue": "default"},
        "app.workers.data_worker.*": {"queue": "default"},
        "app.workers.beat_tasks.*": {"queue": "default"},
        "app.workers.trade_monitor.*": {"queue": "default"},
        "app.workers.kite_ticker_worker.*": {"queue": "default"},
        # Kill tasks always go to the high-priority kill_queue
        "app.workers.kill_worker.*": {"queue": "kill_queue"},
    },
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Asia/Kolkata",
    enable_utc=True,
    worker_prefetch_multiplier=1,
    task_acks_late=True,

    # ── Dead-letter queue (R-8) ───────────────────────────────────────────────
    task_reject_on_worker_lost=True,
    task_queues={
        "default": {},
        "kill_queue": {},
        "dlq": {},  # Dead-letter queue — tasks route here after max retries
    },

    # ── Celery Beat schedule — periodic tasks ─────────────────────────────────
    beat_schedule={
        # STV-3 Layer 2: expunge stale signals every 60 seconds
        "expunge-stale-signals": {
            "task": "app.workers.beat_tasks.expunge_stale_signals",
            "schedule": 60.0,
        },
        # Ingest market data every 30 seconds
        "ingest-market-data": {
            "task": "app.workers.data_worker.ingest_all",
            "schedule": 30.0,
        },
        # Monitor open trades for SL/target/exit rules every 5 seconds
        "monitor-open-trades": {
            "task": "app.workers.trade_monitor.monitor_open_trades",
            "schedule": 5.0,
        },
    },

    # ── Worker observability for Flower (O-5) ─────────────────────────────────
    task_send_sent_event=True,
    worker_send_task_events=True,
)

