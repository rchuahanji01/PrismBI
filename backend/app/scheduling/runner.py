import logging
import os
import signal
import socket
import sys
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import text

from app.audit.service import record_audit_log
from app.core.config import get_settings
from app.database.session import SessionLocal, engine
from app.models.report import (
    ExecutionStatus,
    ReportDefinition,
    ReportExecution,
    ReportSchedule,
    ScheduleFrequency,
)
from app.models.user import User
from app.security.access import EXECUTE, has_report_access
from app.workers.celery_app import execute_report_task

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("bankflow.scheduler")

NODE_ID = f"{socket.gethostname()}-{os.getpid()}"
ADVISORY_LOCK_ID = 98421001  # PostgreSQL advisory lock ID for single active scheduler leader
WEEKDAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")  # cron numbering
RUNNING_STATES = (ExecutionStatus.RUNNING, ExecutionStatus.VALIDATING, ExecutionStatus.GENERATING)


def _weekday(value: str) -> str:
    value = value.strip().lower()
    if value.isdigit() and int(value) <= 7:
        return WEEKDAYS[int(value) % 7]
    if value[:3] in WEEKDAYS:
        return value[:3]
    raise ValueError(f"Unknown day of week: {value}")


def build_trigger(schedule: ReportSchedule, now: datetime) -> CronTrigger:
    """Translate a schedule into a timezone-aware cron trigger. Raises ValueError if invalid."""
    try:
        zone = ZoneInfo(schedule.timezone or "UTC")
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"Unknown timezone: {schedule.timezone}") from exc

    if schedule.frequency == ScheduleFrequency.CRON:
        fields = (schedule.cron_expression or "").split()
        if len(fields) != 5:
            raise ValueError("CRON schedules need a 5-field cron expression")
        minute, hour, day, month, dow = fields
        # APScheduler numbers weekdays from Monday; cron numbers them from Sunday. Use names.
        if dow != "*":
            parts = []
            for item in dow.split(","):
                parts.append("-".join(_weekday(p) for p in item.split("-")))
            dow = ",".join(parts)
        return CronTrigger(minute=minute, hour=hour, day=day, month=month, day_of_week=dow, timezone=zone)

    hour, minute = (int(p) for p in (schedule.execution_time or "08:00").split(":")[:2])
    local = now.astimezone(zone)
    kwargs: dict = {"hour": hour, "minute": minute, "timezone": zone}
    if schedule.frequency == ScheduleFrequency.WEEKLY:
        kwargs["day_of_week"] = _weekday(schedule.day_of_week) if schedule.day_of_week else local.strftime("%a").lower()
    elif schedule.frequency == ScheduleFrequency.MONTHLY:
        kwargs["day"] = schedule.day_of_month or min(local.day, 28)
    return CronTrigger(**kwargs)


def _compute_next_run(schedule: ReportSchedule, now: datetime) -> datetime:
    """Next run strictly after `now`, in UTC."""
    after = now + timedelta(seconds=1)
    fire = build_trigger(schedule, now).get_next_fire_time(None, after)
    if fire is None:
        raise ValueError("Schedule never fires")
    return fire.astimezone(timezone.utc)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _dispatch(db, execution: ReportExecution) -> None:
    try:
        execution.celery_task_id = execute_report_task.delay(execution.id).id
        db.commit()
    except Exception:
        # Stays QUEUED without a task id; the next poll retries the dispatch.
        logger.exception("Could not queue execution #%s", execution.id)
        db.rollback()


def _creator_may_run(db, schedule: ReportSchedule) -> bool:
    user = db.query(User).filter(User.id == schedule.created_by_id).first()
    return bool(user and user.is_active and has_report_access(db, user, schedule.report_id, EXECUTE))


def _fire(db, schedule: ReportSchedule, now: datetime) -> None:
    due = _aware(schedule.next_run_at)
    key = f"sched-{schedule.id}-{due.strftime('%Y%m%d%H%M')}"
    report = db.query(ReportDefinition).filter(ReportDefinition.id == schedule.report_id).first()
    exists = db.query(ReportExecution.id).filter(ReportExecution.idempotency_key == key).first()
    execution = None
    if not exists and report and report.is_active:
        if _creator_may_run(db, schedule):
            execution = ReportExecution(
                report_id=schedule.report_id,
                report_version=report.current_version,
                schedule_id=schedule.id,
                triggered_by_id=schedule.created_by_id,
                idempotency_key=key,
                status=ExecutionStatus.QUEUED,
                output_format=schedule.output_format,
                parameters=schedule.parameters,
            )
            db.add(execution)
        else:
            record_audit_log(
                db, action="SCHEDULE_SKIPPED_UNAUTHORIZED", resource_type="report_schedule",
                resource_id=schedule.id, commit=False,
            )
    schedule.last_run_at = now
    schedule.next_run_at = _compute_next_run(schedule, now)
    schedule.owner_node = NODE_ID
    db.commit()
    if execution:
        _dispatch(db, execution)
        logger.info("Dispatched execution #%s for schedule #%s", execution.id, schedule.id)


def recover_executions(db, now: datetime) -> None:
    """Fail jobs abandoned by a dead worker and queue jobs that never reached the broker."""
    cutoff = now - timedelta(minutes=get_settings().STALE_EXECUTION_MINUTES)
    for execution in db.query(ReportExecution).filter(ReportExecution.status.in_(RUNNING_STATES)).all():
        if execution.started_at and _aware(execution.started_at) < cutoff:
            execution.status = ExecutionStatus.FAILED
            execution.failure_code = "STALE"
            execution.failure_reason = "The worker stopped before finishing this job. Retry it."
            execution.completed_at = now
            record_audit_log(
                db, action="REPORT_EXECUTION_ABANDONED", resource_type="report_execution",
                resource_id=execution.id,
            )
    waiting = db.query(ReportExecution).filter(
        ReportExecution.status == ExecutionStatus.QUEUED, ReportExecution.celery_task_id.is_(None)
    )
    for execution in waiting.all():
        if _aware(execution.created_at) < now - timedelta(minutes=1):
            _dispatch(db, execution)


def _poll(db) -> None:
    now = datetime.now(timezone.utc)
    recover_executions(db, now)
    for schedule in db.query(ReportSchedule).filter(ReportSchedule.is_enabled.is_(True)).all():
        try:
            if schedule.start_date and now < _aware(schedule.start_date):
                continue
            if schedule.end_date and now > _aware(schedule.end_date):
                continue
            if schedule.next_run_at is None:
                schedule.next_run_at = _compute_next_run(schedule, now)
                db.commit()
            elif _aware(schedule.next_run_at) <= now:
                _fire(db, schedule, now)
        except Exception:
            # One broken schedule must not stop the others.
            logger.exception("Schedule #%s failed", schedule.id)
            db.rollback()


def poll_due_schedules() -> None:
    """Run one poll while holding the leader lock on a dedicated connection."""
    db = SessionLocal()
    try:
        if engine.dialect.name != "postgresql":
            _poll(db)
            return
        with engine.connect() as lock:
            if not lock.execute(text(f"SELECT pg_try_advisory_lock({ADVISORY_LOCK_ID})")).scalar():
                return
            try:
                _poll(db)
            finally:
                lock.execute(text(f"SELECT pg_advisory_unlock({ADVISORY_LOCK_ID})"))
                lock.commit()
    except Exception:
        logger.exception("Error while polling due schedules")
    finally:
        db.close()


def main() -> None:
    get_settings()
    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(poll_due_schedules, "interval", seconds=30, id="poll_due_schedules", replace_existing=True)
    scheduler.start()
    logger.info("PrismBI scheduler started on node %s.", NODE_ID)

    running = True

    def _shutdown(signum, frame):
        nonlocal running
        logger.info("Shutting down PrismBI scheduler...")
        running = False

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    try:
        while running:
            time.sleep(5)
    finally:
        scheduler.shutdown(wait=False)
        logger.info("PrismBI scheduler stopped.")
        sys.exit(0)


if __name__ == "__main__":
    main()
