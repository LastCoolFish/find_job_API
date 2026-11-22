from pydantic import BaseModel

from app.schemas.vacancy import VacancyOutSchema


class VacancyRecommendationSchema(BaseModel):
    vacancy: VacancyOutSchema
    score: float
