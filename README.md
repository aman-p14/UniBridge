# UniBridge

A network for students, alumni and applicants, organized around verified university
affiliations. Next.js frontend (`frontend/`), FastAPI + PostgreSQL backend (`backend/`).

## Start here

| Need | Read |
|---|---|
| Run it locally | [docs/UNIBRIDGE_LOCAL_SETUP.md](docs/UNIBRIDGE_LOCAL_SETUP.md), then [backend/README.md](backend/README.md) and [frontend/README.md](frontend/README.md) |
| What it is and for whom | [PRODUCT.md](PRODUCT.md), [docs/product-spec.md](docs/product-spec.md) |
| Design system | [DESIGN.md](DESIGN.md) |
| Architecture, API, data model, conventions | [docs/architecture.md](docs/architecture.md), [docs/api.md](docs/api.md), [docs/data-model.md](docs/data-model.md), [docs/backend-conventions.md](docs/backend-conventions.md), [docs/frontend-conventions.md](docs/frontend-conventions.md) |
| University data and email verification | [docs/UNIBRIDGE_PRODUCTION_DATA_AND_VERIFICATION_PLAN.md](docs/UNIBRIDGE_PRODUCTION_DATA_AND_VERIFICATION_PLAN.md), [docs/UNIBRIDGE_D3_IPEDS_IMPORT_PLAN.md](docs/UNIBRIDGE_D3_IPEDS_IMPORT_PLAN.md) |
| Email delivery operations | [docs/UNIBRIDGE_EMAIL_OPERATIONS_RUNBOOK.md](docs/UNIBRIDGE_EMAIL_OPERATIONS_RUNBOOK.md) |
| Deployment, security and CI | [docs/UNIBRIDGE_DEPLOYMENT_READINESS.md](docs/UNIBRIDGE_DEPLOYMENT_READINESS.md), [docs/UNIBRIDGE_PRODUCTION_SECURITY_CI_PLAN.md](docs/UNIBRIDGE_PRODUCTION_SECURITY_CI_PLAN.md), [docs/UNIBRIDGE_PRIVATE_BETA_CHECKLIST.md](docs/UNIBRIDGE_PRIVATE_BETA_CHECKLIST.md) |
| Manual acceptance testing | [docs/UNIBRIDGE_MANUAL_TEST_STARTER.md](docs/UNIBRIDGE_MANUAL_TEST_STARTER.md), [docs/UNIBRIDGE_FINAL_MANUAL_TEST_PLAN.md](docs/UNIBRIDGE_FINAL_MANUAL_TEST_PLAN.md) |

Nothing is deployed. CI (`.github/workflows/ci.yml`) needs no secrets.
