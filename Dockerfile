FROM node:24-bookworm-slim AS storefront
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci --no-fund --no-audit
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app/backend
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m aisle
COPY backend/ ./
COPY --from=storefront /frontend/dist /app/frontend/dist
USER aisle
EXPOSE 8000
CMD ["sh", "-ec", "python manage.py migrate --noinput && python manage.py seed_demo && exec gunicorn --no-control-socket --workers 3 --bind 0.0.0.0:8000 config.wsgi:application"]
