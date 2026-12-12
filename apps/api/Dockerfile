FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 BURROW_DATA=/var/lib/burrow
WORKDIR /srv
COPY apps/api/requirements.lock /srv/
RUN pip install --no-cache-dir -r requirements.lock && useradd --create-home --uid 10001 burrow && install -d -o burrow -g burrow /var/lib/burrow
ARG WITH_EMBEDDINGS=0
COPY apps/api/ml.in /srv/
RUN if [ "$WITH_EMBEDDINGS" = 1 ]; then pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.8.0 && pip install --no-cache-dir -r ml.in; fi
COPY apps/api/burrow /srv/burrow
USER burrow
EXPOSE 8000
CMD ["uvicorn","burrow.app:app","--host","0.0.0.0","--port","8000","--workers","1","--no-access-log"]
