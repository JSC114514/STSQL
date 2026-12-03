FROM docker.io/library/python:3.11-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 SAFETRAJ_HOST=0.0.0.0 PORT=8000
COPY requirements-demo.txt .
RUN python -m pip install --no-cache-dir -r requirements-demo.txt
COPY safetraj/ safetraj/
COPY scripts/fetch_data.py scripts/start_local.py scripts/
COPY frontend/dist/ frontend/dist/
COPY data_release.json run_demo.py ./
ARG FETCH_DATA=0
RUN if [ "$FETCH_DATA" = 1 ]; then python scripts/fetch_data.py; fi
EXPOSE 8000
ENTRYPOINT ["python","scripts/start_local.py","--serve","--no-browser"]
