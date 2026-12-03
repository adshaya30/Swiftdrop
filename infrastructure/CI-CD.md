# SwiftDrop CI/CD Pipeline

SwiftDrop's pull-request/branch validation workflow is stored at `.github/workflows/ci.yml`. Release image publishing is prepared in `.github/workflows/publish-ghcr.yml`; `.github/workflows/deploy-azure-vm.yml` can deploy only after a successful image-publish workflow and approval by the protected `production` GitHub Environment.

## Triggers

The workflow runs on pushes to `main`, `develop`, and `fix/gate1`, and on pull requests targeting `main` or `develop`. Confirm branch protection/check names in the GitHub repository settings before relying on them for release approval.

## Jobs

- **Frontend** — Uses Node.js 24 and `npm ci`, then runs lint, the full Vitest suite, coverage, and the production build.
- **AI assistant** — Uses Python 3.12 and runs the Chat assistant tests with coverage in mock-provider mode; no API key is used.
- **Backend matrix** — Builds and runs `verify` for each of the seven Java projects: the API gateway and six microservices. It uses Java 21 and a temporary PostgreSQL 16 service on the runner. Matrix fail-fast is disabled so results are reported for every service.
- **Compose validation** — Checks both the development Compose stack (including Mailpit) and production stack (excluding Mailpit) with generated fake values. It does not start containers or write a `.env` file.

The CI workflow grants only `contents: read`. It contains no application credentials and has no publishing or deployment steps.

## Viewing results

After the workflow is pushed to GitHub, open the repository's **Actions** tab, select **SwiftDrop CI**, and open a run to see each job and matrix service result. Pull request checks also appear in the pull request's **Checks** section. A failed frontend command or Maven build/test fails its job and is shown in that step's logs.

## Future publishing and deployment

The GHCR workflow runs only on `v*` tags, requires the tagged commit to be on `main` and have a successful `ci.yml` run for that exact commit, builds nine images (including `ai-assistant`), and uses the automatically provided `GITHUB_TOKEN` with `packages: write`. It publishes immutable release tags. The Azure workflow uses pinned SSH host verification and the protected `production` Environment. Repository Environment secrets and the VM's read-only GHCR authentication still need manual configuration. See [deployment readiness](../docs/DEPLOYMENT_READINESS.md) for the manual setup steps and test status.
