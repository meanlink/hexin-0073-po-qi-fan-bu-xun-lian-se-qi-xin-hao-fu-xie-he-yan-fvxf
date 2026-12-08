from fastapi import APIRouter
from domain import deck_routes, plate_routes, read_routes

router = APIRouter()
router.include_router(deck_routes.router)
router.include_router(plate_routes.router)
router.include_router(read_routes.router)
