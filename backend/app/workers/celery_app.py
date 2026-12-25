from celery import Celery

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models.report import ExecutionStatus, ReportExecution
from app.services.execution_service import run_execution_pipeline

settings = get_settings()

celery_app = Celery(
    "bankflow",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_soft_time_limit=settings.STALE_EXECUTION_MINUTES * 60 - 60,
    task_time_limit=settings.STALE_EXECUTION_MINUTES * 60,
    broker_connection_retry_on_startup=True,
)


@celery_app.task(name="bankflow.execute_report", bind=True, max_retries=2)
def execute_report_task(self, execution_id: int) -> dict[str, str | int]:
    db = SessionLocal()
    try:
        execution = db.query(ReportExecution).filter(ReportExecution.id == execution_id).first()
        if not execution:
            return {"status": "NOT_FOUND", "execution_id": execution_id}

        result = run_execution_pipeline(db, execution_id)
        # Only connectivity problems are transient; validation or policy failures would just repeat.
        if (
            result.status == ExecutionStatus.FAILED
            and result.failure_code == "CONNECTION"
            and result.retry_count < result.max_retries
        ):
            result.retry_count += 1
            result.status = ExecutionStatus.QUEUED
            db.commit()
            raise self.retry(countdown=15 * 2 ** (result.retry_count - 1))
        return {"status": result.status.value, "execution_id": execution_id}
    finally:
        db.close()
