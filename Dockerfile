FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["sh", "-c", "if [ ! -s /app/artifacts/vacancy_tfidf.joblib ]; then python -m app.scripts.retraining_tfidf || exit 1; fi; exec uvicorn main:app --host 0.0.0.0 --port 8000"]
