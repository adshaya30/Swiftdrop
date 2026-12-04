# SwiftDrop Final Verification & Test Report (`docs/test-reports/FINAL_TEST_REPORT.md`)

**Branch:** `fix/finalize` (branched from `fix/uat-issues`)  
**Date:** 2026-12-04  

---

## 1. Test Organization & Commands

| Layer | Framework / Tooling | Full CI / Docker Command | Unit / Local Non-Docker Command |
|---|---|---|---|
| **Backend (Java 21 / Spring Boot 3.5)** | JUnit 5, Mockito, MockMvc, Testcontainers (PostgreSQL 16 & RabbitMQ 4), JaCoCo (>= 70% check in `verify`) | `cd backend && ./mvnw -B clean verify` | `cd backend && ./mvnw -B -pl <module> test` |
| **Frontend (React 19 / Vite 6)** | Vitest, React Testing Library, jsdom, ESLint, Vite build | `cd frontend && npm run lint && npm run build && npm test -- --coverage` | `cd frontend && npm run lint && npm run build && npm test` |
| **AI Assistant (FastAPI)** | `pytest`, `pytest-cov` (>= 70%) | `cd backend/ai-assistant && pytest --cov=app --cov-report=term-missing --cov-fail-under=70` | Same |
| **Mock Merchant** | Node.js test runner | `cd tools/mock-merchant && npm test` | Same |

---

## 2. Observed Test Results (Actual Runs on `fix/finalize`)

| Suite / Module | Command Executed | Observed Result | Notes |
|---|---|---|---|
| **Frontend ESLint** | `cd frontend; npm run lint` | **PASS** (0 errors, 1 pre-existing warning in `coverage/block-navigation.js`) | Ran after final edit |
| **Frontend Production Build** | `cd frontend; npm run build` | **PASS** (3,142 modules transformed) | Ran after final edit |
| **Frontend Test Suite** | `cd frontend; npm test` | **PASS** — **35 test files passed (35), 522 tests passed (522)** | Includes new tests for Bug A, Bug B, Phase 2 nav, Phase 3 admin timeline/delivery, Phase 5 order approval |
| **`backend/common-core`** | `./mvnw -B --no-transfer-progress -pl common-core,auth-service test` | **PASS** — **19 tests run, 0 failures, 0 errors, 0 skipped** | Ran after `ParcelStatus` & `EnumsTest` update |
| **`backend/auth-service`** | `./mvnw -B --no-transfer-progress -pl common-core,auth-service test` | **PASS** — **225 tests run, 0 failures, 0 errors, 0 skipped** | Includes `MerchantAdminServiceTest` & `InternalLookupControllerTest` |
| **`backend/api-gateway`** | `./mvnw -B --no-transfer-progress -pl parcel-service,notification-service,delivery-service,tracking-service,api-gateway test` | **PASS** — **14 tests run, 0 failures, 0 errors, 0 skipped** | Includes SSE route tests |
| **`backend/notification-service`** | `./mvnw -B --no-transfer-progress -pl notification-service "-Dtest=!NotificationServiceIntegrationTest" test` | **PASS** — **73 tests run, 0 failures, 0 errors, 0 skipped** | `NotificationServiceIntegrationTest` requires Docker (`Testcontainers`) |
| **`backend/parcel-service`** | `./mvnw -B --no-transfer-progress -pl parcel-service -Dtest="ParcelDetailMapperTests,ParcelEventHandlerTest,ParcelTransitionServiceTests,ParcelCreationServiceTests,IdempotencyServiceTests" test` | **PASS** — **79 tests run, 0 failures, 0 errors, 0 skipped** | Full module run failed only on 109 `AbstractParcelDatabaseTest` (Testcontainers) cases due to no Docker daemon |

---

## 3. Environment Limitation & Tests Requiring Docker

This Windows workspace does not have a running Docker daemon (`Could not find a valid Docker environment`), so Testcontainers-backed tests could not execute locally:
- `common-lib`: `EventConsumerFlowTest`, `OutboxBrokerOutageTest`, `RabbitEventsTest`
- `parcel-service`: `AbstractParcelDatabaseTest` subclasses (`ParcelApplicationTests`, `CustomerParcelApiTests`, `MerchantOrderCreateApiTests`, `MerchantOrderQueryApiTests`, `ReceiptApiTests`, `AdminParcelController*`, `ParcelTransitionIntegrationTests`)
- `notification-service`: `NotificationServiceIntegrationTest`
- `delivery-service` & `tracking-service`: PostgreSQL / RabbitMQ integration suites (and all `-P verify` / `./mvnw verify` runs in CI `.github/workflows/ci.yml` execute them on Linux runners with Docker).
