from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

import joblib
from scipy.sparse import csr_matrix
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

if TYPE_CHECKING:
    from app.db.models.VacancyModel import VacancyModel


ARTIFACT_PATH = Path(__file__).resolve().parents[2] / "artifacts" / "vacancy_tfidf.joblib"


class TfidfArtifact(TypedDict):
    vectorizer: TfidfVectorizer
    vacancy_vectors: csr_matrix
    vacancy_ids: list[int]


def vacancy_to_text(vacancy: "VacancyModel") -> str:
    """Build one document from the vacancy title, description and skills."""
    fields = [vacancy.job_title, vacancy.description]
    fields.extend(skill.name for skill in vacancy.skills)
    return "\n".join(fields)


def load_tfidf_artifact(path: Path = ARTIFACT_PATH) -> TfidfArtifact:
    """Load the index produced by the project's retraining script."""
    return joblib.load(path)


def rank_vacancies(
    skills_text: str,
    artifact: TfidfArtifact,
    limit: int = 10,
    *,
    exclude_vacancy_id: int | None = None,
) -> list[tuple[int, float]]:
    """Rank positive matches, optionally omitting the source vacancy."""
    if limit <= 0 or not skills_text.strip():
        return []

    skills_vector = artifact["vectorizer"].transform([skills_text])
    excluded_ids = {exclude_vacancy_id} if exclude_vacancy_id is not None else set()
    return rank_vacancies_by_vector(skills_vector, artifact, limit, excluded_ids=excluded_ids)


def rank_vacancies_by_vector(
    vector: csr_matrix,
    artifact: TfidfArtifact,
    limit: int,
    *,
    excluded_ids: set[int],
) -> list[tuple[int, float]]:
    """Compare a TF-IDF vector with the catalog and return the top positive matches."""
    if limit <= 0:
        return []

    matches = list(score_vacancies_by_vector(vector, artifact, excluded_ids=excluded_ids))
    matches.sort(key=lambda match: (-match[1], match[0]))
    return matches[:limit]


def score_vacancies_by_vector(
    vector: csr_matrix, artifact: TfidfArtifact, *, excluded_ids: set[int],
) -> Iterator[tuple[int, float]]:
    if vector.nnz == 0 or not artifact["vacancy_ids"]:
        return
    scores = cosine_similarity(vector, artifact["vacancy_vectors"])[0]
    for vacancy_id, score in zip(artifact["vacancy_ids"], scores, strict=True):
        if score > 0 and vacancy_id not in excluded_ids:
            yield vacancy_id, float(score)
