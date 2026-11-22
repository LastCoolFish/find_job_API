from app.db.models.VacancyModel import VacancyModel
from app.recommendations.activity import rank_vacancies_by_activity
from app.recommendations.tfidf import TfidfArtifact, rank_vacancies, vacancy_to_text
from app.repositories.EventRepository import EventRepository
from app.repositories.ProfileRepository import ProfileRepository
from app.repositories.VacancyRepository import VacancyRepository


class RecommendationRepository:
    def __init__(self, artifact: TfidfArtifact) -> None:
        self.artifact = artifact
        self.vacancies = VacancyRepository()
        self.profiles = ProfileRepository()
        self.events = EventRepository()

    async def get_similar_vacancies_by_id(
        self, vacancy_id: int, limit: int = 10
    ) -> list[tuple[VacancyModel, float]]:
        """Find vacancies similar to an existing vacancy, excluding the source."""
        vacancy = await self.vacancies.get_by_id(vacancy_id)
        if vacancy is None:
            return []

        matches = rank_vacancies(
            vacancy_to_text(vacancy), self.artifact, limit, exclude_vacancy_id=vacancy_id
        )
        return await self._load_matches(matches)

    async def get_vacancies_by_user_skills(
        self, user_id: int, limit: int = 10
    ) -> list[tuple[VacancyModel, float]]:
        """Find vacancies matching the skills in the user's profile."""
        profile = await self.profiles.get_by_user_id(user_id)
        if profile is None or not profile.skills:
            return []

        skills_text = "\n".join(skill.name for skill in profile.skills)
        matches = rank_vacancies(skills_text, self.artifact, limit)
        return await self._load_matches(matches)

    async def get_vacancies_by_user_activity(
        self, user_id: int, limit: int = 10
    ) -> list[tuple[VacancyModel, float]]:
        """Find vacancies similar to the current texts of vacancies in the user's history."""
        if limit <= 0:
            return []

        vacancy_history = await self.events.get_vacancy_weights_by_user_id(user_id)
        matches = rank_vacancies_by_activity(vacancy_history, self.artifact, limit)
        return await self._load_matches(matches)

    async def _load_matches(
        self, matches: list[tuple[int, float]]
    ) -> list[tuple[VacancyModel, float]]:
        if not matches:
            return []

        vacancies = await self.vacancies.get_by_ids([vacancy_id for vacancy_id, _ in matches])
        vacancies_by_id = {vacancy.id: vacancy for vacancy in vacancies}
        return [
            (vacancies_by_id[vacancy_id], score)
            for vacancy_id, score in matches
            if vacancy_id in vacancies_by_id
        ]
