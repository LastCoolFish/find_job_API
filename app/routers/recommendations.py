from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from app.repositories.RecommendationRepository import RecommendationRepository
from app.schemas.recommendation import VacancyRecommendationSchema
from app.schemas.vacancy import VacancyOutSchema
from dependencies import CurrentUser


router = APIRouter(prefix="/recommendations", tags=["recommendations"])


def get_recommendation_repository(request: Request) -> RecommendationRepository:
    repository = request.app.state.recommendation_repository
    if repository is None:
        raise HTTPException(status_code=503, detail="Recommendation model is unavailable")
    return repository


RecommendationRepoDep = Annotated[RecommendationRepository, Depends(get_recommendation_repository)]
RecommendationLimit = Annotated[int, Query(ge=1, le=100)]


@router.get("/vacancies/{vacancy_id}")
async def get_vacancy_recommendations(
    vacancy_id: Annotated[int, Path(gt=0)],
    repository: RecommendationRepoDep,
    limit: RecommendationLimit = 10,
) -> list[VacancyRecommendationSchema]:
    """Return vacancies similar to the given vacancy, excluding the source."""
    matches = await repository.get_similar_vacancies_by_id(vacancy_id, limit)
    return [
        VacancyRecommendationSchema(vacancy=VacancyOutSchema.model_validate(vacancy), score=score)
        for vacancy, score in matches
    ]


@router.get("/me/skills")
async def get_user_recommendations(
    current_user: CurrentUser,
    repository: RecommendationRepoDep,
    limit: RecommendationLimit = 10,
) -> list[VacancyRecommendationSchema]:
    """Return vacancies matching the authenticated user's profile skills."""
    matches = await repository.get_vacancies_by_user_skills(current_user.id, limit)
    return [
        VacancyRecommendationSchema(vacancy=VacancyOutSchema.model_validate(vacancy), score=score)
        for vacancy, score in matches
    ]


@router.get("/me/activity")
async def get_user_activity_recommendations(
    current_user: CurrentUser,
    repository: RecommendationRepoDep,
    limit: RecommendationLimit = 10,
) -> list[VacancyRecommendationSchema]:
    """Return recommendations based on the authenticated user's recent vacancy activity."""
    matches = await repository.get_vacancies_by_user_activity(current_user.id, limit)
    return [
        VacancyRecommendationSchema(vacancy=VacancyOutSchema.model_validate(vacancy), score=score)
        for vacancy, score in matches
    ]
