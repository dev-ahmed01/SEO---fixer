# SEO Fixer v0.5 — deployment runbook

**Status:** The codebase now includes Docker, tenant-scoped REST API, React portal, separate workers, SQL migration, and AWS/GCP Kubernetes templates. No AWS or GCP cluster, domain, secret store, managed database, storage bucket, customer IdP, model weights, or registry image was created by these commits. This is a **pre-production beta foundation**, not a live deployment or security certification.

## System architecture

- React + Vite portal, served by unprivileged Nginx; OIDC authorization-code + PKCE. Browser uses JWT bearer access tokens scoped to this API audience.
- FastAPI validates issuer, audience, expiry and signing key through a pinned OIDC JWKS URL. User memberships are role checked; API keys are salted with a server-side HMAC pepper, scoped, expire and are revocable.
- PostgreSQL holds organisations, memberships, ownership-verified sites, crawl jobs, reports, integration summaries, encrypted credentials, API keys, webhooks and beta feedback.
- Dedicated crawler workers poll Postgres with row locking (SKIP LOCKED), run the existing SEO Fixer audit with bounded page/depth/request settings and store report artifacts; a separate scheduler creates daily/weekly jobs.
- Private object storage is a shared local Docker volume for a development pilot, Amazon S3 for EKS, and Google Cloud Storage for GKE.
- Optional private ML container only serves previously trained importance models. No source code automatically retrains a model from beta customer data.

## Local Docker pilot

Requires Docker Compose, an OIDC provider with a registered SPA origin http://localhost:8080, and a configured API audience. The access token must be a signed JWT for the API.

~~~bash
cp .env.example .env
# Replace placeholders. Generate independent strong secrets and a Fernet encryption key.
docker compose build
docker compose up -d postgres
docker compose run --rm api alembic upgrade head
docker compose up -d api worker scheduler web
curl -f http://localhost:8080/api/healthz
~~~

Open http://localhost:8080. Sign in, create an organisation, add a public HTTPS domain, publish its displayed TXT record at _seo-fixer-verification.DOMAIN, and verify ownership before triggering a crawl. Ownership verification expires after 30 days.

In Compose, API is an internal container service and the portal binds to 127.0.0.1:8080. This setup is intended for a local pilot or trusted sandbox, **not public production**, because local Compose does not enforce the cloud egress policy needed for untrusted crawls. Use URL-safe generated PostgreSQL passwords, or URL-encode reserved characters.

## AWS EKS and GCP GKE

Both overlays build on k8s/base. Choose one:

- AWS: k8s/overlays/eks — S3 + IAM role for service accounts (IRSA).
- GCP: k8s/overlays/gke — Cloud Storage + Workload Identity Federation.

Provision a private Kubernetes cluster, managed PostgreSQL (RDS/Cloud SQL), private encrypted object bucket, TLS ingress, external DNS, audit logs, secret store, backup lifecycle, OIDC provider, and outbound firewall/proxy. None is provisioned automatically by the repo. Kubernetes manifest image paths ghcr.io/dev-ahmed01/seo-fixer-api:0.5.0 and seo-fixer-web:0.5.0 are examples; publish immutable approved images first.

Populate the ConfigMap with the real bucket, issuer, audience, frontend origin, JWKS URL and public hostname. Update ingressClassName and certificate issuer to installed controllers. Provision secrets with a vault CSI driver or External Secrets operator, **not plaintext manifests**:

| Kubernetes Secret | Keys |
| --- | --- |
| seo-api-secrets | DATABASE_URL, API_KEY_PEPPER, CREDENTIAL_ENCRYPTION_KEY |
| seo-worker-secrets | DATABASE_URL, CREDENTIAL_ENCRYPTION_KEY |
| seo-scheduler-secrets | DATABASE_URL |
| seo-ml-secrets (optional) | INTERNAL_ML_TOKEN |

Grant API and worker identity least-privilege GetObject / PutObject to only the private artifact bucket. Neither web nor scheduler needs artifact IAM access. Use unique object keys prefixed by organisation and crawl job IDs. Do not store long-lived cloud service-account keys in source control or container env.

Create namespace, required config and secrets first, then run the one-time schema migration job k8s/ops/migrate-job.yaml. Use a **unique Job name** for later revisions. Then apply the selected overlay:

~~~bash
kubectl apply -k k8s/overlays/eks
# Or, after configuring GCP:
kubectl apply -k k8s/overlays/gke
kubectl -n seo-fixer get deploy,pods,ingress
~~~

The baseline Alembic migration assumes an **empty SaaS database**. Never point it at an unrelated production database. Later schema changes require separate incremental Alembic revisions, DB backups, and rollout/rollback procedures.

### Network isolation is still a production blocker

The network policy limits egress by port but does **not** prevent all private HTTPS targets, DNS rebinding or cloud metadata access through every possible path. Crawler/webhook workers process third-party URLs, making them SSRF-sensitive. Before internet exposure, enforce destination IP restrictions **at a dedicated egress gateway/firewall after DNS resolution**, block loopback/link-local/RFC1918/cluster/VPC/metadata ranges, and make browser sessions run with restricted filesystem and metadata access. Apply global API gateway rate limits, per-tenant quotas, strict object storage access, and timeouts. Run independent penetration/security testing including tenant isolation.

The current polling queue is suitable for limited beta workloads. For sustained multi-million-page crawls, design persistent distributed crawl frontiers and adopt a managed queue (e.g. SQS/Pub/Sub), work leasing/heartbeats, metrics-based autoscaling, strict tenant quotas and per-domain politeness across workers.

## Integrations

- WordPress: authorised public/REST post metadata, read only. Automatic optimisation publishing, sitemap-import scheduling, revision-aware draft approval and rollback are **not yet shipped**.
- Shopify: read-only GraphQL Admin 2026-10 product and collection sample; requests need an approved app access token with correct scopes. CMS writes are disabled.
- Google Analytics 4: small Data API runReport sample containing pageviews and bounce rate. Requires delegated credentials.
- Google Search Console: Search Analytics query sample with impressions, clicks, CTR and **average position**, not live SERP competitor rankings.
- Zapier: configured as an HTTPS outbound webhook. Consumers verify HMAC-SHA256 against raw request bytes. Delivery IDs let receivers deduplicate retries.

Current beta connection forms accept authorised access tokens. **OAuth installation, consent screens, refresh tokens and rotation** need to be implemented before general customer onboarding.

## REST API

FastAPI exposes /openapi.json and /docs in trusted environments. Key routes use /v1/organizations/{organization_id}/...:

- POST /v1/organizations — create organisation (authenticated OIDC user).
- GET/POST /sites — list or create HTTPS sites; PATCH /sites/{id} for schedule, keywords and competitors; POST /sites/{id}/verify for DNS.
- POST /sites/{id}/crawl — enqueue bounded crawl; GET /jobs and GET /jobs/{id}/report; GET /jobs/{id}/artifact/{filename} for scoped exports.
- POST /audits/import — bounded input from authorized external SEO tools, scoped to a verified site.
- POST/GET/DELETE /keys — create, list and revoke scoped API keys (admin+).
- POST/GET /integrations — store read-only encrypted connection; POST /integrations/{id}/sync.
- POST/GET/DELETE /webhooks — manage signed outbound event endpoints.
- POST/GET /feedback — submit and inspect human labels for audit issues (no automated ML training).

Use Authorization: Bearer ACCESS_TOKEN for OIDC users; API keys use Authorization: ApiKey sfk_... with restricted scopes. Never share a user JWT, access token or signing secret in issue reports or browser code.

## Beta acceptance and production backlog

Before onboarding paying customers: verify real OIDC flows and expiry, test two tenants with overlapping sites, verify DNS protection and crawl limits, simulate worker restarts and S3/GCS errors, run authorized WordPress/Shopify/GA/GSC smoke tests, validate TLS, private bucket policies, key rotation, backups/restores, data export/deletion and retention enforcement, CDN/CSP, logging hygiene, and rate limits.

Feedback can be labeled true-positive/false-positive/unclear and inspected by administrators. It is **not** used for training without dataset consent, independent review, feature leakage checks and held-out validation. CMS fix proposals remain review-only. Production write actions require explicit approvals, version checks, preview and rollback.

**Not yet complete:** cloud rollout, domain/IdP setup, OAuth refresh, operational runbooks/SLOs, external security audit, database RLS, customer self-service data erasure, end-to-end performance/mobile validation against live sites, distributed scraping at millions of URLs, ML accuracy validation on real data and unattended CMS publishing.

Sources: https://developers.google.com/analytics/devguides/reporting/data/v1/rest, https://developers.google.com/webmaster-tools/v1/searchanalytics/query, https://shopify.dev/docs/api/admin-graphql/latest, https://cheatsheetseries.owasp.org/cheatsheets/Kubernetes_Security_Cheat_Sheet.html


## v0.6 migration / compatibility notes

Before upgrading an existing v0.5 SaaS database, take a verified PostgreSQL backup, then apply Alembic revision 0002_gsc using the migration job. This adds the search_metrics table (organisation/site scoped; query/page/date metrics), and does not delete previous tables. For a new database, upgrade from zero to head.

The Search performance portal currently uses a manual administrator-triggered GSC sync: authorized delegated GSC access token required, up to 1,000 page/query/date rows for a 1–31 day period, data ending at least three days ago. The source may provide only high-volume query rows. Position is an impression-weighted average, not a real-time localized rank.

The access-log analyzer is intentionally local CLI only; do not upload raw customer logs to the SaaS. It removes raw IP, referrer, user-agent and request query strings from saved aggregates. Claimed Googlebot requests are not verified bot identities.

A distributed crawler, live third-party backlink provider, ranking feed, full Google OAuth refresh and approved CMS publishing remain separate gated features.
