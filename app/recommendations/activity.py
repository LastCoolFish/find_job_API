from scipy.sparse import csr_matrix
from app.recommendations.tfidf import TfidfArtifact, rank_vacancies_by_vector, score_vacancies_by_vector


def _build_interest_vector(
    vacancy_history: dict[int, tuple[str, int]], artifact: TfidfArtifact
) -> csr_matrix | None:
    """Transform current vacancy texts and average them by interaction weight."""
    texts = []
    weights = []
    for vacancy_text, weight in vacancy_history.values():
        if weight > 0 and vacancy_text.strip():
            texts.append(vacancy_text)
            weights.append(weight)

    if not texts:
        return None

    vectors = artifact["vectorizer"].transform(texts)
    weighted_sum = csr_matrix([weights]) @ vectors
    return weighted_sum / sum(weights)


def rank_vacancies_by_activity(
    vacancy_history: dict[int, tuple[str, int]],
    artifact: TfidfArtifact,
    limit: int = 10,
) -> list[tuple[int, float]]:
    """Rank vacancies by the user's activity and exclude vacancies from that history."""
    if limit <= 0 or not vacancy_history:
        return []

    interest_vector = _build_interest_vector(vacancy_history, artifact)
    if interest_vector is None:
        return []

    return rank_vacancies_by_vector(
        interest_vector, artifact, limit, excluded_ids=set(vacancy_history)
    )


def count_activity_matches(
    histories: dict[int, dict[int, tuple[str, int]]], candidates: TfidfArtifact,
) -> dict[int, int]:
    """Count new vacancies above the score threshold without a top-N cap."""
    counts = {}
    for user_id, history in histories.items():
        interest_vector = _build_interest_vector(history, candidates)
        if interest_vector is None:
            continue
        counts[user_id] = sum(
            score > 0.75
            for _, score in score_vacancies_by_vector(interest_vector, candidates, excluded_ids=set(history))
        )
    return counts
