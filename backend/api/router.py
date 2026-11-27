"""Collect the implemented v1 endpoints."""

from fastapi import APIRouter

from backend.api.admin import router as admin_router
from backend.api.auth import router as auth_router
from backend.api.customers import router as customers_router
from backend.api.finance import router as finance_router
from backend.api.health import router as health_router
from backend.api.inventory import router as inventory_router
from backend.api.public import router as public_router
from backend.api.repairs import router as repair_router

router = APIRouter(prefix="/api/v1")
router.include_router(health_router)
router.include_router(inventory_router)
router.include_router(finance_router)
router.include_router(customers_router)
router.include_router(auth_router)
router.include_router(public_router)
router.include_router(repair_router)
router.include_router(admin_router)
