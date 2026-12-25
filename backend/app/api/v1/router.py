from fastapi import APIRouter

from app.api.v1 import (
    approvals,
    audit,
    auth,
    connections,
    dashboard,
    dashboard_templates,
    dashboards,
    datasets,
    deliveries,
    executions,
    reports,
    schedules,
    shares,
    users,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(dashboard.router)
api_router.include_router(dashboard_templates.router)
api_router.include_router(dashboards.router)
api_router.include_router(datasets.router)
api_router.include_router(audit.router)
api_router.include_router(connections.router)
api_router.include_router(shares.router)
api_router.include_router(reports.router)
api_router.include_router(executions.router)
api_router.include_router(schedules.router)
api_router.include_router(approvals.router)
api_router.include_router(deliveries.router)
