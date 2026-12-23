FROM python:3.12.8-slim
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.lock .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.lock && pip check
RUN python -m pip install --no-cache-dir --only-binary=:all: pip==26.3.1 && pip check
COPY app/retrieval/model.py /tmp/traceops_model.py
RUN python /tmp/traceops_model.py --download /opt/traceops-model
COPY app app
COPY migrations migrations
RUN useradd --uid 10001 --create-home traceops
RUN mkdir -p /var/lib/traceops/indexes /var/lib/traceops/evaluation /var/lib/traceops/coverage && chown -R traceops:traceops /var/lib/traceops
USER traceops
CMD ["uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
