# SwiftDrop deployment preparation

This document records the prepared local release path and the manual actions still required. No code is pushed and no Azure resources are changed by these artifacts.

## End-to-end test plan

The full-stack script is `infrastructure/scripts/smoke-test.ps1` (PowerShell) and `infrastructure/scripts/smoke-test.sh` (Bash). It registers a customer, creates a parcel, authenticates seeded/admin roles, assigns a courier, advances delivery state, checks tracking, and checks Mailpit. For local full-stack runs, the default Compose command loads `compose.override.yaml`, which adds Mailpit and its development startup dependencies. The production deployment script explicitly loads only `compose.yaml` and `compose.production.yaml`; Mailpit is absent and the production override requires real SMTP settings. The smoke test may create persistent records and sends workflow events, so run it only against a disposable database and Mailpit instance.

The latest requested smoke-test run was not executed: automatic approval review could not proceed because of an account usage limit. No retry or alternate approval path was used. Run it manually after the approval limit clears; this status is not a test result.

### Staged execution and acceptance

1. **Static CI:** on a pull request, require frontend lint/build, all seven backend Maven `verify` jobs, and Compose configuration validation. Review every failed job before considering a release.
2. **Isolated infrastructure:** create a fresh Compose project and fresh `.env` with unique random passwords. Do not reuse production or older local volumes. Start Postgres, RabbitMQ, and Mailpit; require PostgreSQL `pg_isready`, RabbitMQ diagnostics, and Mailpit API health to pass.
3. **Backend groups:** start auth and pricing; then parcel and delivery; then tracking and notification. Require each service's `/actuator/health/readiness` check to be healthy and verify Flyway/schema startup in logs. Check RabbitMQ connections and Postgres databases without printing credentials.
4. **Web entrypoints:** build and start frontend, require `/healthz` to return HTTP 200, then start gateway and require its Compose readiness check. Check gateway public route isolation: `/actuator/**` and `/internal/**` must return 404.
5. **Customer path:** register a uniquely named test user; log in and receive a token or refresh cookie; query public districts; request a quote; create a parcel using a unique `Idempotency-Key`; repeat that request and verify it does not create a second parcel.
6. **Operations path:** authenticate admin/dispatcher and courier accounts; assign the created parcel; transition through `PICKED_UP`, `IN_TRANSIT`, `OUT_FOR_DELIVERY`, and `DELIVERED`; verify public tracking reaches `DELIVERED` and the notification is visible in Mailpit.
7. **Webhook path:** against a dedicated HTTPS test receiver, verify signature generation and delivery retry behavior. Verify HTTP and private/loopback/link-local targets are rejected in production mode. Do not use production merchant endpoints for tests.
8. **Browser/security path:** verify HTTPS redirect and certificate; `Secure`, `HttpOnly`, and `SameSite=Strict` refresh-cookie attributes; exact-origin CORS preflight; HSTS and other security headers; public health and API routes; and that direct internet requests to VM database, broker, management, or service ports are blocked.
9. **Release record:** save job results, image digests, Compose health output, external HTTPS results, and smoke summary. Redact tokens, passwords, cookies, request bodies containing personal data, and environment output.

### Script review notes

- The existing smoke scripts default to `Password123!` if the expected bootstrap/demo value cannot be read. For a real run, fail closed if bootstrap credentials are missing rather than relying on that fallback; never echo `.env` or enable shell tracing (`set -x`).
- Demo courier/dispatcher accounts require demo seed data, which is disabled by default. Enable only on the disposable test stack with explicit test credentials or provision dedicated test roles. A missing demo user makes the later workflow checks skip/fail.
- The optional merchant flow requires `MERCHANT_CLIENT_ID` and `MERCHANT_CLIENT_SECRET`; use dedicated disposable merchant credentials.
- The script's customer/parcel state is not automatically deleted. Dispose of the isolated test project only after retaining any needed logs and results, and only after explicit operator review.

## Production security review

- **JWT files:** the auth image runs as UID/GID `10001`. On the VM, install a production-specific key pair at `infrastructure/keys/`; set private key owner/group to `root:10001`, mode `0640`, and public key mode `0644`. The private key is mounted only into auth and read-only. Back up the private key securely; losing it invalidates token signing continuity. Never put PEM contents in GitHub Secrets logs or artifacts.
- **Refresh cookies:** `RefreshCookieFactory` sets HttpOnly, SameSite Strict and takes Secure from `COOKIE_SECURE`. Production override forces `COOKIE_SECURE=true`; verify the actual `Set-Cookie` response over HTTPS. Local development keeps it false.
- **CORS:** gateway now accepts `PUBLIC_BASE_URL`, explicit comma-separated `CORS_ALLOWED_ORIGINS`, and localhost Vite origins only when the `dev` Spring profile is active. Production Compose requires the exact HTTPS site origin. Do not use `*`, URL paths, internal Docker hostnames, or localhost in production. Same-origin Caddy routing should normally need no cross-origin browser request.
- **Webhook SSRF:** production override forces HTTPS-only destinations and blocks private/loopback targets. `SsrfValidator` resolves and checks all DNS addresses at validation time. DNS rebinding between validation and connection remains a residual risk; before onboarding untrusted webhook URLs, use an egress proxy/firewall that blocks private, loopback, link-local, metadata, and internal network ranges at connection time. The dev settings deliberately allow local HTTP/private targets for the mock merchant.
- **Internal API key and encryption key:** use independent, high-entropy values for `INTERNAL_API_KEY` and a base64 encoding of 32 random bytes for `WEBHOOK_SECRET_ENCRYPTION_KEY`. Rotation needs coordination across services; webhook-key rotation also needs a migration/re-encryption plan for stored secrets.
- **Admin bootstrap:** configure a unique strong `BOOTSTRAP_ADMIN_PASSWORD` before first start. Bootstrap creates the initial admin only when none exists; changing the environment value later does not rotate an existing admin password. Rotate credentials through the supported admin process immediately after first access.
- **TLS/edge:** Caddy obtains and renews certificates automatically after DNS points to the VM and inbound TCP 80/443 are reachable. It routes `/api/*` to the gateway and all other paths to the frontend. The gateway and app ports bind to loopback; expose only 80/443 publicly. Review HSTS scope before adding `includeSubDomains` or preload.
- **Environment risks:** production must not use Mailpit, mock LLM, mock SMS, Swagger, demo seed, insecure cookies, permissive webhook settings, or localhost URLs. Production Compose requires `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` so Chat cannot silently run in mock mode. Store that key only in the protected VM `.env`. It also forces SMTP authentication and STARTTLS for the production notification service; the provided template uses submission port 587. A real SMS provider is not implemented in this repository; SMS delivery is not production-ready until an adapter and credentials exist. Set real SMTP settings and validate delivery before release.
- **Other VM controls:** use a supported Ubuntu LTS image, security updates, restricted SSH source IPs/keys, Azure NSG rules for 22 (restricted), 80 and 443 only, disk monitoring, encrypted backups, and restore drills. Do not expose Postgres 5432/host port, RabbitMQ 5672/15672, management 8090, service ports, or frontend 5173.

## Caddy and production Compose

Prepared files:

- `deploy/Caddyfile` — HTTPS site, security headers, API/frontend routing.
- `compose.override.yaml` — local-only Mailpit and development startup dependencies; it is excluded from production because the deployment script names its Compose files explicitly.
- `compose.production.yaml` — Caddy edge plus secure cookies, HSTS, strict webhook settings, and required real SMTP settings.
- `deploy/.env.production.example` — production variable template with placeholders only.
- `deploy/azure-vm-deploy.sh` — tagged GHCR deployment with per-container and HTTPS/API health checks; on a failed update it restores the previous `.env` tag and starts the previous release. It never removes containers or volumes.

The VM deployment project name is fixed to `swiftdrop-prod`; this keeps its named database and RabbitMQ volumes stable between releases. Do not change the project name after creating production data. The deploy script checks that Mailpit is absent from the resolved production Compose services and rejects `SMTP_HOST=mailpit`. It needs Bash, Docker Compose v2, `curl`, `stat`, and a pre-authenticated Docker client for `ghcr.io`.

## GHCR workflow and GitHub configuration

`.github/workflows/publish-ghcr.yml` publishes nine `linux/amd64` images when a version tag is pushed, including the Chat `ai-assistant`. Before building, it validates the `vMAJOR.MINOR.PATCH` format, requires the tagged commit to be reachable from `main`, and requires a successful `ci.yml` run on `main` for that exact commit. It uses the per-run `GITHUB_TOKEN` and `packages: write`; **no repository Actions secret is required for publishing**. Images are tagged `ghcr.io/OWNER/REPOSITORY/SERVICE:vX.Y.Z`; no `latest` tag is published. The CI workflow runs frontend lint, tests, coverage and build, Python assistant tests, seven backend Maven verification jobs, and Compose validation.

Required repository setup:

1. Enable GitHub Actions and package publishing for the repository; ensure the GHCR packages are private until an explicit decision makes them public.
2. Protect `develop` and `main`; require CI checks and review. Protect release tags (or restrict tag creation) so only approved maintainers can publish.
3. Merge reviewed source through the chosen branch strategy, wait for CI, then create/push a signed or otherwise verified `vX.Y.Z` tag from the approved `main` commit. The publish workflow independently rejects malformed version tags and commits not reachable from `main`.
4. On the VM, authenticate to GHCR with a dedicated read-only package token (`read:packages` only), not a developer PAT with write/admin scope. Prefer a credential helper; do not put that token in `.env` or a shell history.

The prepared `.github/workflows/deploy-azure-vm.yml` listens for a successful GHCR publish, validates the release tag, then deploys through pinned SSH. It targets the `production` GitHub Environment. Before enabling it, create Environment secrets (not repository-wide secrets) for `AZURE_VM_HOST`, `AZURE_VM_USER`, `AZURE_VM_SSH_PRIVATE_KEY`, and pinned `AZURE_VM_KNOWN_HOSTS`; require at least one production Environment reviewer and restrict deployment refs to approved release tags. The workflow is inert until merged to the default branch and the publishing workflow is active there. The VM must already be authenticated to GHCR with read-only access. No image-pull token is sent through Actions.

## Manual Azure VM setup

1. Use the existing Ubuntu 24.04 VM. Confirm its static public IP, DNS A record for `APP_DOMAIN`, data disk capacity, backup policy, and NSG. Permit inbound 80/443; restrict SSH; deny direct app/database/broker ports. Do not recreate the VM.
2. Verify the existing Docker Engine and Compose v2 on the VM; do not reinstall them. Confirm `curl` is available; Caddy is supplied as a container. Review OS updates and configure disk/CPU/memory monitoring.
3. Clone the approved release source to `/opt/swiftdrop` (or copy the compose/deploy files from the exact release). Create `/opt/swiftdrop/.env` from `deploy/.env.production.example`; set mode `600`; replace all placeholders with independently generated secrets. Set `IMAGE_NAMESPACE=ghcr.io/OWNER/REPOSITORY`, `IMAGE_TAG` to an already-published release, and exact `APP_DOMAIN`, `PUBLIC_BASE_URL`, and `CORS_ALLOWED_ORIGINS`.
4. Generate the production JWT key pair offline or on the VM using the repository script; apply owner/group/modes above. On Linux, `sudo chown root:10001 infrastructure/keys/swiftdrop_private.pem && sudo chmod 0640 infrastructure/keys/swiftdrop_private.pem && sudo chmod 0644 infrastructure/keys/swiftdrop_public.pem`. Do not reuse local development keys. Store an encrypted, access-controlled backup.
5. Configure real SMTP and the Anthropic API key/provider needed by the production Chat assistant. Do not claim SMS is available until a real provider integration exists. Keep Google credentials empty unless OAuth consent, redirect URI, and domain are configured.
6. Authenticate Docker to GHCR with read-only package access. For an interactive session, read the token without echo and pass it through stdin (`read -rsp 'GHCR read token: ' GHCR_TOKEN; printf '%s' "$GHCR_TOKEN" | docker login ghcr.io --username "$GHCR_USER" --password-stdin; unset GHCR_TOKEN`). Make sure the release image set exists before starting.
7. From `/opt/swiftdrop`, run the deployment script with the release tag. The first run has no prior healthy release to roll back to; bootstrap the VM with a known-good image set and confirm backup/restore before treating it as production.
8. Verify DNS, HTTPS certificate renewal, cookie flags, CORS, HSTS, application workflows, SMTP, webhook egress controls, VM firewall, and encrypted backup restoration. Record image digests and the tested release.

### Required GitHub Secrets

| Workflow/use | Secret | Required now? | Purpose |
|---|---|---:|---|
| GHCR publish | `GITHUB_TOKEN` | Provided by GitHub | Workflow-scoped package write; no manual secret |
| Azure auto-deploy Environment | `AZURE_VM_HOST` | Required to enable auto-deploy | VM hostname/IP |
| Azure auto-deploy Environment | `AZURE_VM_USER` | Required to enable auto-deploy | Restricted deployment account |
| Azure auto-deploy Environment | `AZURE_VM_SSH_PRIVATE_KEY` | Required to enable auto-deploy | Deploy key stored in protected Environment |
| Azure auto-deploy Environment | `AZURE_VM_KNOWN_HOSTS` | Required to enable auto-deploy | Pinned SSH host key; never use `ssh-keyscan` at deploy time as trust-on-first-use |

Production application values belong in the VM secret manager/protected `.env`, not in GitHub workflow secrets unless a reviewed workflow specifically needs them. Never print secret values in Actions or deployment logs.

## Git branch and release recommendation

The former local branch `feature/member-9-notifications` was at `72734d6`; that commit is also `origin/develop`/`origin/HEAD`. Git reported 56 commits ahead of `origin/feature/member-9-notifications` because that remote feature ref is older. A local branch `deployment/github-prep-20261202` has now been created from the freshly fetched `origin/develop` tip. The deployment-preparation changes remain uncommitted on that branch. Do not push the older feature branch or force-update any remote ref.

Recommended path: review and commit these changes on `deployment/github-prep-20261202`; open a PR to `develop`; require CI and review; promote the tested merge to protected `main`; create `vX.Y.Z` only from the approved `main` commit. Publishing is tag-triggered. Keep emergency fixes on a short-lived `hotfix/*` branch from `main`, merge them back to `develop`, and tag only after checks pass.

### Exact Git commands for the operator

The branch has already been created locally and the working tree is intentionally uncommitted. After reviewing the file list and accepting the local changes:

```powershell
git status --short --branch
git diff --check
git diff
git add -u
git add .github/workflows/ci.yml .github/workflows/publish-ghcr.yml .github/workflows/deploy-azure-vm.yml compose.override.yaml compose.production.yaml deploy/Caddyfile deploy/azure-vm-deploy.sh deploy/.env.production.example docs/DEPLOYMENT_READINESS.md
git diff --cached --check
git status --short
git commit -m "Prepare SwiftDrop GHCR and Azure deployment"
```

`git add -u` stages tracked edits only; the second `git add` names the new safe templates and workflow files. It does not stage ignored `.env` or production PEM files. Before opening a PR, refresh and compare the base:

```powershell
git fetch origin develop
git rev-list --left-right --count origin/develop...HEAD
git log --oneline origin/develop..HEAD
```

If `develop` advanced, rebase this committed branch onto `origin/develop`, resolve and review conflicts, then rerun CI. After your separate approval to push, the command will be:

```powershell
git push --set-upstream origin deployment/github-prep-20261202
```

Then open a PR from `deployment/github-prep-20261202` into `develop`; wait for CI/review. Do not merge until you separately approve. Promote only through the protected `main` process, then create a release tag only after separate approval. No push, merge, or tag has been performed.

## Readiness and remaining manual work

Prepared: production CORS behavior, production Compose security overrides, Caddy config, GHCR publish workflow, VM deployment/rollback script, production environment template, and test/setup documentation.

Still required: run CI after a reviewed push; manual end-to-end smoke after approval limits allow it; validate the workflow on an approved release tag; provision DNS/VM/NSG/storage/backups; generate and securely transfer production secrets and JWT keys; GHCR read-only authentication; configure SMTP; implement/configure real SMS; review webhook egress enforcement against DNS rebinding; and perform an operator-led first deployment and rollback/restore drill. No deployment or push has been performed.
