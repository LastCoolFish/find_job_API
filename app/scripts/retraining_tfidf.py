import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer

from app.db.engine import engine
from app.recommendations.tfidf import ARTIFACT_PATH, TfidfArtifact, vacancy_to_text
from app.repositories.VacancyRepository import VacancyRepository


async def retrain(output_path: Path = ARTIFACT_PATH, *, allow_empty: bool = False) -> None:
    vacancies, _ = await VacancyRepository().get_all(sort_by="id")
    if not vacancies:
        if allow_empty:
            print("Vacancy catalog is empty. Recommendations will be available after indexing.")
            return
        raise ValueError("Cannot train TF-IDF: the vacancy catalog is empty.")

    texts = [vacancy_to_text(vacancy) for vacancy in vacancies]
    vectorizer = TfidfVectorizer()
    vacancy_vectors = vectorizer.fit_transform(texts)

    artifact: TfidfArtifact = {
        "vectorizer": vectorizer,
        "vacancy_vectors": vacancy_vectors,
        "vacancy_ids": [vacancy.id for vacancy in vacancies],
    }

    # Keep the previous artifact available until the new file is fully written.
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_path.parent) as temporary_dir:
        temporary_path = Path(temporary_dir) / output_path.name
        joblib.dump(artifact, temporary_path)
        temporary_path.replace(output_path)

    print(f"Saved {len(vacancies)} vacancies to {output_path}")


async def main() -> None:
    try:
        await retrain()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
