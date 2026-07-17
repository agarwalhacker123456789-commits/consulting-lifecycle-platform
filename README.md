# Consulting Lifecycle Platform

FastAPI/PostgreSQL backend for unified CRM, short-term loans, and multi-year subsidy claim workflows.

## Run locally

1. Copy `.env.example` to `.env`. Generate `FIELD_ENCRYPTION_KEY` with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` and `JWT_SECRET_KEY` with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
2. Run `docker compose up -d`.
3. Install with `pip install -e ".[dev]"` or `pip install -r requirements.txt`.
4. Create an Alembic migration from `app.models.Base.metadata`, then run `alembic upgrade head`.
5. Start API: `python -m app.main`.
6. Start worker and scheduler: `celery -A app.tasks.celery worker -l info` and `celery -A app.tasks.celery beat -l info`.

## Authentication and permissions

Obtain a JWT from `POST /api/v1/auth/token` using the OAuth2 password form. `ADMIN` can access all routes, `EMPLOYEE` can access the dashboard but cannot access Tally integration, and `SYSTEM` is intended for Tally integration only. Create the first administrator directly through a controlled migration/bootstrap process; subsequent users can be created by an administrator at `POST /api/v1/users`.

The dashboard is `GET /api/v1/dashboard/matrix`. The Tally endpoint is `POST /api/v1/integrations/tally/sync-payment`. All claim transitions should go through `WorkflowService.transition_claim` inside a transaction.

Run tests with `pytest`.

## Required production variables

Production startup fails immediately unless these values are supplied:

- `ENV=production`
- `DATABASE_URL` — Render/Railway-style `postgres://` and `postgresql://` URLs are converted to `postgresql+asyncpg://` automatically.
- `GEMINI_API_KEY`
- `FIELD_ENCRYPTION_KEY`
- `JWT_SECRET_KEY`

Optional values are `PORT` (default `8000`), `WEB_CONCURRENCY` (default `2`), `REDIS_URL`, and `ACCESS_TOKEN_EXPIRE_MINUTES`.

## Validate the production image locally

```bash
cp .env.example .env
# Fill every secret in .env, then:
docker compose -f docker-compose.prod.yml config
docker compose -f docker-compose.prod.yml build
docker compose -f docker-compose.prod.yml up -d
curl http://localhost:8000/health
```

## Deploy from GitHub to Render

1. Push the repository:

```bash
git init
git add .
git commit -m "Prepare cloud deployment"
git branch -M main
git remote add origin https://github.com/YOUR_ORG/YOUR_REPOSITORY.git
git push -u origin main
```

2. In Render, create PostgreSQL and Redis services, then create a Web Service from the GitHub repository using Docker.
3. Set the health-check path to `/health` and add all required production variables. Use the managed PostgreSQL URL for `DATABASE_URL` and managed Redis URL for `REDIS_URL`.
4. The Docker command already binds Gunicorn to `0.0.0.0:$PORT`; no custom start command is required.
5. Create two additional background services from the same repository with commands:

```bash
celery -A app.tasks.celery worker --loglevel=INFO
celery -A app.tasks.celery beat --loglevel=INFO
```

## Deploy from GitHub to Railway

```bash
railway login
railway init
railway add --database postgres
railway add --database redis
railway variables set ENV=production GEMINI_API_KEY=YOUR_KEY FIELD_ENCRYPTION_KEY=YOUR_FERNET_KEY JWT_SECRET_KEY=YOUR_RANDOM_SECRET
railway up
railway domain
```

Map Railway's PostgreSQL and Redis connection variables to `DATABASE_URL` and `REDIS_URL`. Railway supplies `PORT`; the container reads it automatically.

## Deploy the container to AWS ECR/ECS

```bash
aws ecr create-repository --repository-name consulting-lifecycle-platform
aws ecr get-login-password --region YOUR_REGION | docker login --username AWS --password-stdin YOUR_ACCOUNT.dkr.ecr.YOUR_REGION.amazonaws.com
docker build --target runtime -t consulting-lifecycle-platform .
docker tag consulting-lifecycle-platform:latest YOUR_ACCOUNT.dkr.ecr.YOUR_REGION.amazonaws.com/consulting-lifecycle-platform:latest
docker push YOUR_ACCOUNT.dkr.ecr.YOUR_REGION.amazonaws.com/consulting-lifecycle-platform:latest
```

Create an ECS/Fargate task using that image, configure container port `8000`, pass secrets from AWS Secrets Manager, connect `DATABASE_URL` to RDS PostgreSQL and `REDIS_URL` to ElastiCache, and route an Application Load Balancer health check to `/health`. Run separate ECS services for the Celery worker and beat commands shown above.
