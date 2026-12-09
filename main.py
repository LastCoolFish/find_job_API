from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.recommendations.tfidf import load_tfidf_artifact
from app.repositories.RecommendationRepository import RecommendationRepository
from logging_config import get_logger
from app.routers.admin_device_tokens import router as admin_device_tokens_router
from app.routers.analytics import router as analytics_router
from app.routers.auth import router as auth_router
from app.routers.events import router as events_router
from app.routers.health import router as health_router
from app.routers.internal_vacancies import router as internal_vacancies_router
from app.routers.orders import router as orders_router
from app.routers.profiles import router as profiles_router
from app.routers.recommendations import router as recommendations_router
from app.routers.skills import router as skills_router
from app.routers.users import email_router as user_email_router
from app.routers.users import router as users_router
from app.routers.vacancies import router as vacancies_router

logger = get_logger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        artifact = load_tfidf_artifact()
    except FileNotFoundError:
        logger.warning("Recommendation index is missing. Run app.scripts.retraining_tfidf.")
        app.state.recommendation_repository = None
    else:
        app.state.recommendation_repository = RecommendationRepository(artifact)
    yield


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Retry-After"],
)

app.include_router(admin_device_tokens_router)
app.include_router(analytics_router)
app.include_router(auth_router)
app.include_router(events_router)
app.include_router(health_router)
app.include_router(internal_vacancies_router)
app.include_router(orders_router)
app.include_router(profiles_router)
app.include_router(recommendations_router)
app.include_router(skills_router)
app.include_router(user_email_router)
app.include_router(users_router)
app.include_router(vacancies_router)
