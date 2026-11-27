from fastapi import APIRouter

from app.api.routes import applications, auth, companies, stats, users

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(companies.router)
api_router.include_router(applications.router)
api_router.include_router(stats.router)
