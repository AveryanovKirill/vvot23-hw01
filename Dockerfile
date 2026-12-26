FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml .
COPY photoarchive/ photoarchive/
RUN pip install --no-cache-dir .
WORKDIR /demo
CMD ["sh"]
