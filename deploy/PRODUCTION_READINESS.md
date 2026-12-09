# GeoSense production readiness

```mermaid
flowchart LR
  Web[React and Mapbox] --> API[FastAPI Container App]
  API --> DB[PostgreSQL and PostGIS]
  API --> RAG[Notes and pgvector]
  API --> Assets[Loaded city assets]
  Actions[GitHub Actions] -->|OIDC| Azure[Azure identity]
  Actions --> OpenAQ
  Actions --> GEE[Earth Engine]
  Actions --> DB
  Actions --> Blob[Private versioned Blob bundles]
  Blob --> Assets
  Actions -->|Authenticated checksum reload| API
```

## Hosted verification, December 9 at 15:26 IST

Remote refs verified: main at 112061abcf7de4d09e53d29e0839c9b415cd112c and durable-pipeline at 67f3bd9fdbbc44469c3f7dfe8ae13bcb20636199. The workflow-only registration candidate is 1c8147c0ab830233f32f61dfc673e8832fea7da4 on local branch chore/register-scheduled-ingestion. The candidate skips ingestion unless dispatched on durable-pipeline, since main has the legacy runner without prepare mode. actionlint 1.7.7 passed. The API image workflow ignores a workflow-only commit, but render.yaml enables commit-triggered deployment without a path filter and the webhook list is inaccessible. Confirm actual connected hosting settings before pushing the candidate to main. The candidate is local.

GitHub reports repository WRITE. The branch reports protected=false and no effective rules were returned. The Actions policy query returned 403. The workflow registration query, main contents query and production environment, secret and variable queries returned 404. The release workflow file is visible at its development ref. Repository secrets listed only MAPBOX_PUBLIC_TOKEN and repository variables listed none. Environment-scoped settings remain unknown. The local PostgreSQL hostname resolved, but TCP 5432 timed out before TLS or authentication. Hosted runner connectivity and audit grants remain unverified. No hosted run, artifact or runner-side access evidence exists. The workflow keeps its private-derived archives in runner temporary storage and records hashes in the run summary. Durable artifact retention would require an approved destination.

Both reviewed local images still match the IDs and OCI revision labels below. Anonymous GHCR manifest queries for both full source-SHA tags returned 404. GitHub listed no runs for either exact source SHA. The existing frontend workflow uses a fixed historical release tag and the API workflow publishes latest. Neither is a verified publication path for these candidates. ARM revision inventory failed with WinError 10054. Active image digests, healthiest rollback revisions and serving replicas remain unverified.

Live health reported database ok. Readiness returned 404 and OpenAPI advertised no expected_sha256 reload parameter. The system-status response did not expose a loaded checksum. All cities served expired AQI and November 21 NDVI, Water Health and LST windows. NDMI returned 404. Composite still returned November 25 outputs with air listed as an input while the AQI endpoint reported expired. The private latest pointer still matches the reviewed blob and checksum below. The previous pointer names bundles/geosense-data-20261125T114202Z.tar.gz with SHA-256 431bdd95a39b1d3f7c195650c80404619db9a96508cc43d33e0a030542e3fec4. The active Blob object exists and reports 278,039,475 bytes. The full active archive download was stopped after it made no visible progress. Neither archive byte checksum was independently verified in this run. A Blob pointer provides data rollback evidence, independently of application rollback.

Live Edge walkthrough selected three cities and all five controls. It recorded one canvas, 221 successful Mapbox responses, 246 canceled Mapbox requests, zero page exceptions and zero console errors. API calls used the production origin and no observed API responses failed. Expired/unavailable AQI text was not confirmed in the sampled live UI states. Pixel-level visual verification remains open.

## Final completion handoff

- Public frontend returned HTTP 200 at https://azwebodcij72zfek46.wonderfulrock-df4f34b7.eastasia.azurecontainerapps.io. Public API health reported a working database at https://azapiodcij72zfek46.wonderfulrock-df4f34b7.eastasia.azurecontainerapps.io. Its active OpenAPI still lacks readiness and the expected checksum reload parameter.
- All three live AQI endpoints reported expired. The local Azure identity verified the current pointer still names bundles/geosense-data-20261125T130440Z.tar.gz with SHA-256 d0e8473f4117ed6fac469c1b3f1d2ac60295ce7b0a3dccff2907d0a7f64d42aa. The live RAG status reports 59 notes, zero document passages and no active vector store. Its embedded evaluation is historical evidence.
- The existing exact-source API image remains linux/amd64 with OCI revision fe76b1c4d52b91d1bb662d934ad11dce140ce3a9 and local image ID sha256:b1193f1445d86db64f8644ef85ed69476f98b0a389567f8e997922711d7c1fad. The verified frontend patch hash remains 93b5358d53d9e002310d092b1975ea5b54e4d4d007f8d663c69579c8f14fbc06. The three-file commit awaits release-owner approval.
- The isolated ingestion workflow now includes the same durable-pipeline ref guard as the registration candidate, alongside the separate archive summary enhancement. actionlint 1.7.7 passed. Remote main and durable-pipeline still point to 112061abcf7de4d09e53d29e0839c9b415cd112c and 67f3bd9fdbbc44469c3f7dfe8ae13bcb20636199. GitHub still has no registered Scheduled Data Ingestion workflow. The proposed six-hour AQI and weekly satellite cadence remains inactive.

## Final release execution gate

The Azure API revision inventory succeeded using read-only ARM REST through Windows HTTPS and the existing Azure CLI identity after Azure CLI revision requests reset. Both Container Apps use Single revision mode. Each serving revision is Healthy at 100 percent traffic with one ready replica. The current GHCR tags resolve anonymously to the following digests. These are registry resolutions of the serving tags. The replica API does not report its loaded image digest.

| Application | Serving revision and rollback image source | GHCR manifest digest |
|---|---|---|
| API | azapiodcij72zfek46--latest, geosense-api:112061abcf7de4d09e53d29e0839c9b415cd112c | sha256:d468abfd74a7c4169da95552f3022890dc4b831492375e082b4d4871545667ef |
| Frontend | azwebodcij72zfek46--latest, geosense-client:4148a48b654cca06741cd53daac2bf3af69c3ec0 | sha256:455998f469f3b1088c71c59e796f6a48291975f8c48dcb9a5085f4b96fc95a93 |

Single revision mode makes the verified image digests the rollback references for an authorized image-only update. Both apps have user-assigned identities. Preserve the effective configuration and verify the migration flag before rollout. Exact candidate SHA tags for the local API and both frontend builds returned GHCR 404. The browser-tested frontend image labels revision d5fb0119cf5c6a94cba03474ccc841bbe037fa87. Git could not resolve that object locally and GitHub returned 422. Commit the exact reviewed frontend source in isolation with authorization, then build and verify the new image against its resolvable revision. Review registry automation before any push.

The default branch still lacks the ingestion workflow. No hosting-owner confirmation was available. The existing one-file candidate remains a fast-forward from the observed main tip 112061abcf7de4d09e53d29e0839c9b415cd112c. Validate the exact remote main tip again before applying it. OIDC environment, hosted runner access, and required ingestion credentials remain unverified. The private latest and previous pointer names and recorded checksums matched the last review. Live AQI is still expired in every city and the deployed API lacks readiness and checksum reload support.

## Browser investigation and hosting handoff

Edge tested the local production image with the browser origin set to the public frontend hostname and real calls to the public GeoSense API. Before the fix there were 140 console error entries, all from 35 Mapbox error events. Each event produced four GeoSense log entries (event, error object, error message and timestamp). The exact error was "The layer 'background' does not exist in the map's style." The stack was Mapbox Style._checkLayer, Style.getPaintProperty, Map.getPaintProperty, and GeoSense applyMunicipalityPaint in client/src/hooks/index.js. Two events occurred at initial load, 14 during city selection, and 19 during layer switching. The app was trying to look up a fixed background layer ID in a style without that ID. The repaint now targets existing layers of type background. Error reporting remains active.

After the fix there were zero console errors, zero page exceptions, no HTTP errors and 449 successful Mapbox responses. The repeat run exercised all three cities, five controls per city, explicit AQI expiry text, a periodic Composite request and rapid switching that finished with a Mumbai response. The browser logged 302 canceled Mapbox requests and three canceled public API requests during the run with rapid switching. The original run recorded 250 canceled Mapbox requests. Cancellation counts are separate from console errors. Full pixel-level visual verification and hosted readiness remain open. Production Docker build and frontend lint passed. The fix is local.

Hosting owner: Please review DrashithHegde/GeoSense and confirm which branch and path filters deploy each connected app. Does a push to main deploy anything? Would adding only .github/workflows/scheduled-ingestion.yml trigger Render, an Azure integration, Vercel or another service/webhook? If that one-file change would deploy, identify the supported path exclusion or registration route that avoids deploying application code. The tracked render.yaml says autoDeployTrigger: commit and the current GitHub identity cannot inspect webhooks. We need this confirmation before applying 1c8147c0ab830233f32f61dfc673e8832fea7da4 to main. The commit registers the manual workflow and skips the ingestion job on refs other than durable-pipeline. After confirmation, apply only the registration file and verify it appears in Actions.

For future hosted preparation, verify GitHub Settings > Environments > production, approved reviewers and the eligible durable-pipeline ref. Check Azure variable names AZURE_CLIENT_ID, AZURE_TENANT_ID and AZURE_SUBSCRIPTION_ID and secret names OPENAQ_AQI_KEY and GEE_SERVICE_ACCOUNT_JSON. Verify the existing Entra issuer, subject and audience listed below and private Blob read access from the GitHub-hosted runner. PostgreSQL is unnecessary in prepare mode. Its TLS and restricted audit permissions are separate publication gates. The available GitHub identity has write but no admin access. The environment request returned 404 and the webhook query required admin:repo_hook. Repository-level data visible to this identity lists MAPBOX_PUBLIC_TOKEN and zero variables. Environment-level settings and hosted OIDC are unverified.

## Follow-up release preparation

Application releases build reviewed API and frontend sources into digest-pinned images and use the existing Container Apps revision mechanism. Data preparation is a separate GitHub Actions dispatch. OpenAQ and Earth Engine outputs feed the city manifests and Composite, then validated archives and SHA-256 summaries. The separately gated publisher uses a private Blob archive and conditional pointer update. The API reload verifies the expected SHA-256. The frontend polls the API for current layer metadata and uses the versioned asset URLs returned by that API.

Preparation writes archive names, sizes and SHA-256 values to the run summary. Archives contain assets derived from the private baseline and remain in runner temporary storage. This public repository is unsuitable for persisting the full archives through Actions artifacts without a separate access review. A durable copy requires an approved restricted destination. Manual OIDC and source validation precede any schedule activation. Candidate UTC schedules remain minute 23 every six hours for AQI and 03:17 Mondays for satellite processing, with Landsat preflight and shared concurrency. Scheduled publication requires separate approval.

The frontend refresh now rechecks satellite and Composite metadata independently of AQI. Expired AQI has its own message, and past station counts are labeled as belonging to the last build. NDMI remains a supporting measurement and has no standalone map control. Local release regression passed 207 backend tests with six lifecycle warnings, frontend lint, the Linux production container build, actionlint, YAML and Bash checks. The Windows Vite build hit an HTML proxy error involving short and long paths to the isolated checkout. The updated frontend image is local and uncommitted and requires an immutable source revision before publication.

## December 9 development release

The development destination is `DrashithHegde/GeoSense:durable-pipeline`. The production branch is `main`. A read-back of the remote development ref confirmed application source `fe76b1c4d52b91d1bb662d934ad11dce140ce3a9`. The application commits in order are fc26a4b (AQI), d4bb668 (satellite), 005949a (Composite and publication), 12720b6 (API), 77684d8 (client), e5687d1 (manual workflow) and fe76b1c (runtime and test dependencies). Use `git ls-remote origin refs/heads/durable-pipeline` for the documentation tip.

The release checkout passed 207 tests with the offline embedding model, zero skips and six FastAPI lifecycle warnings. The 243-test result below describes the broader working tree, which includes independent RAG and ML work. Lint, production frontend build, actionlint 1.7.7 and Bash syntax passed. The bundle contained the configured production API and a public Mapbox token, and the localhost API fallback was absent.

Local images (Docker image IDs, not registry manifest digests):

| Local image | Source revision | Image ID |
|---|---|---|
| geosense-api:review-fe76b1c4d52b91d1bb662d934ad11dce140ce3a9 | fe76b1c4d52b91d1bb662d934ad11dce140ce3a9 | sha256:21a4c80c00b9b1bc9b295b893559fcce277d0ac0a2e37718403974260849bdec |
| geosense-client:review-e5687d190e6373adad92bf6dfb373afd63c165c7 | e5687d190e6373adad92bf6dfb373afd63c165c7 | sha256:b0eaf07d81b69fe40aade5153086d044bf0cc7451831160471b3bbbeeedf327b |

Backend image smoke tests used a read-only local preview mount, MIGRATE_ON_START=0 and no hosted DB credentials. All 18 city/metric metadata checks passed and a wrong bundle checksum returned 503. Frontend image served root and SPA fallback on port 8080. In Edge, loopback origin failed the deployed API CORS restriction. Serving the same local image to the test browser under the production frontend origin allowed all three city switches, all five controls, 226 successful Mapbox responses and the production API origin. December 2026 test observations still show expired API AQI and historical November source dates on the live backend. Visible expired text was confirmed for Delhi; Mumbai and Bengaluru checks did not confirm it at sampling time. Mapbox requests were canceled during switches; zero page exceptions. Full visual layer sign-off is pending.

GitHub acknowledged WRITE for the repository, listed three registered workflows, and returned zero environments visible on its environment list. The default branch lacks scheduled-ingestion.yml (contents endpoint 404). The prepare-only workflow exists on the development branch. No hosted run ID exists for this release. The repository administrator should register the workflow on the default branch through reviewed workflow-only changes, confirm the protected production environment, permitted development ref, reviewers and secret names, then verify the existing federation before dispatch. A deployment or merge requires separate approval. Use:

~~~bash
gh workflow run scheduled-ingestion.yml --repo DrashithHegde/GeoSense --ref durable-pipeline -f job=full -f city=all
~~~

Capture the Actions URL, approved ref, Azure Login result, private pointer read and per-city hashes. Verify hosted PostgreSQL DNS, TCP, TLS and audit grants from that runner, plus Key Vault access by name. The published private baseline was last verified as bundles/geosense-data-20261125T130440Z.tar.gz / d0e8473f4117ed6fac469c1b3f1d2ac60295ce7b0a3dccff2907d0a7f64d42aa. Re-read before any publication. Obtain approval for any grants, networking or deployment. Use the revision/replica inventory and rollback checks below. Configure MIGRATE_ON_START=0 for a future image-only rollout, preserve ingress/identity/secret references and CORS, and verify health, required bundle checksum and dependency access before moving traffic. Production lacks /api/ready and checksum-specific reload parameters. No Azure write or audit insert occurred. Restoring satellite layers, or publishing any Delhi/Bengaluru artifacts, requires separate scope approval.

## Audit findings

| Class | Evidence and impact | Correction and approval |
|---|---|---|
| Production blocker | The last verified production AQI was expired in all cities. The previous session could read the private Blob pointer, while ARM reset and the PostgreSQL port was unreachable. | Obtain an authorized runner with Blob access, reload credentials and narrowly scoped database access. Verify a manual run before enabling cron. |
| Production blocker | The previous live RAG check reported keyword retrieval and zero document passages. Startup can run with optional RAG. | Verify hosted index and provider access, then configure required RAG only when the index passes the readiness CLI. Corpus recovery and configuration require separate approval. |
| Reliability | Shared bundle publication can race and reload can acknowledge an older local marker. | Conditional writes against the fetched base blob and checksum, content-addressed archives, and checksum-specific reload. GitHub uses one shared publication group. |
| Reliability | Satellite workflows could publish changed source layers while retaining a previous Composite. | Make Composite follow source and render tasks. Skip work when all satellite inputs are unchanged. |
| Security | IaC declares Key Vault and a managed identity. The identity has storage-account scope for Blob contribution and a Key Vault role that can manage secrets. Live scopes and secret references are unverified. | Verify effective access. Use container-scoped Blob roles and read-only secret access for runtime where supported. Changing assignments requires approval. |
| Security | Checkout workflow configuration and local environment files require separate review. The current local frontend Dockerfile is a development image and the production GHCR workflow checks out an explicit source SHA. | Keep production release SHA and build secret controls. Verify the actual release Dockerfile and OCI digest before rollout. |
| Scalability | The API has one worker, local raster files, a per-process pool and pgvector. Bundle extraction requires staging space in addition to loaded assets. No measured production concurrency or resource limits were available. | Set finite DB connect/pool waits. Measure replica memory, disk and request latency on a canary. Set pool size relative to the hosted connection limit. |
| Observability | The health response is process-oriented and historically could return 200 during DB outage. Layer status could display expired AQI as generated. | Use `/api/health` for liveness and `/api/ready` for rollout readiness. Check `/api/system/status?city=...` for source dates, expired AQI, Composite dependencies, loaded bundle and ingestion records. |
| Operations | Alembic tracks application schema including `ingestion_runs`. pgvector corpus provisioning uses its own tooling. IaC specifies seven days of PostgreSQL backup retention. Effective hosted retention and restore history are unverified. | Inventory hosted schema and backup settings read-only. Validate restores in isolation before authorizing recovery. |

## Manual jobs and proposed schedule

| Job | Candidate cadence after validation | Dependency and runtime |
|---|---|---|
| AQI and Composite | Every six hours, at minute 23 UTC | OpenAQ, existing all-city bundle and station eligibility. A single local pull can take several minutes. Each generator has a 30-minute cap and the shared workflow has a 360-minute cap. Confirm full runner runtime before enabling. |
| Sentinel-2 NDVI, water and indices | Manual initially. Consider weekly after a verified manual run | New source imagery, Earth Engine credentials, render, then Composite. Each source step has a 30-minute cap. |
| Landsat LST | Manual initially. Consider every 14 days after verified runs | New Landsat imagery, Earth Engine, render, then Composite. |
| ML | Manual after validated inputs and when results are needed | Reads the published city assets. Measure runtime and confirm hosted write permissions separately. |
| RAG maintenance | Manual | Verified corpus snapshot, model version and a separate recovery or refresh procedure. |

GitHub-hosted Actions is the ingestion orchestrator. The local workflow offers five manual choices. Each selected city starts from a checksum-verified private baseline in runner temporary storage. AQI, satellite, LST, Composite and full preparation share the same entrypoint. Satellite previews optionally accept `-f end_date=YYYY-MM-DD` (exclusive UTC). Each successful city produces an independently validated preview archive and SHA-256 in the run summary. Temporary archives expire with the runner. A failed city makes the workflow fail while allowing the other cities to run. The workflow has no publish flag or reload/database secrets.

After the workflow has been reviewed and registered on an eligible ref, use:

~~~bash
gh workflow run scheduled-ingestion.yml -f job=aqi -f city=mumbai
gh workflow run scheduled-ingestion.yml -f job=satellite -f city=delhi
gh workflow run scheduled-ingestion.yml -f job=lst -f city=bengaluru
gh workflow run scheduled-ingestion.yml -f job=composite -f city=mumbai
gh workflow run scheduled-ingestion.yml -f job=full -f city=all
~~~

Use the Actions run ID and attempt to correlate city logs and archive hashes. The runner needs private Blob read access through OIDC, OpenAQ credentials for AQI, and Earth Engine credentials for satellite acquisition. Verify hosted DNS/TLS and access separately for Blob, Key Vault and PostgreSQL before considering publication. Prepare mode needs neither PostgreSQL nor a reload credential. Cron examples are inactive. Adding any scheduled trigger requires approval, verification of the schedule-to-task mapping, and an independently verified publication and recovery path.

### December 9 local and cloud evidence

At 01:43 IST on December 9, the deployed AQI endpoint reported expired for all three cities. NDVI, Water Health and LST had November 21 window ends. NDMI returned HTTP 404. Composite returned November 25 processing dates. The deployed OpenAPI still lacked checksum-specific reload parameters and readiness. The private storage pointer read via the local CLI matched the reviewed baseline. Both protected-environment and workflow REST queries returned HTTP 404 with the available GitHub identity. Those results leave existence and permissions unresolved.

The operational run uses isolated files. GitHub Actions has sole responsibility for scheduling. API startup no longer launches the legacy automatic AQI writer in the local code. Until a separately approved deployment, check effective configuration and behavior on each production replica. The operator must verify the runner's OIDC credentials, protected ref, Blob permissions, database TLS/grants, existing admin secret and serving-replica checksums before publication. Maintain the production NO-GO while any check is outstanding.

All three isolated runs completed on December 9 IST using real OpenAQ and Earth Engine. All satellite windows end December 8 UTC. Scene counts apply to the window, not to every pixel.

| City | Latest AQI UTC, December 8 | Eligible stations | Supported pixels | Sentinel-2 / Landsat scenes | Latest Sentinel-2 / Landsat acquisition (December UTC) |
|---|---|---:|---:|---:|---|
| Mumbai | 16:30 | 27 | 9,728 / 9,728 | 19 / 10 | 7 / 1 |
| Delhi | 16:15 | 55 | 21,850 / 21,973 | 16 / 14 | 4 / 3 |
| Bengaluru | 14:15 | 7 | 8,603 / 9,485 | 7 / 5 | 3 / 5 |

Isolated archives are under `%TEMP%/geo-manual-7962bf0f-1e8a-48f4-8361-549335cd0a5f`. These single-city archives are for verification only. The shared production pointer requires an all-city bundle with changes limited to the authorized layers.

| Archive | SHA-256 |
|---|---|
| mumbai-aqi-preview.tar.gz | 1876f11fdf73f08c136e3d9e1c90c94afa5b6d5ae6790bfee7c345e435fa5244 |
| mumbai-full.tar.gz | 1b9221127b9fcdbb4b7bdaa9e897b93c78ccfb56c76fc7c5e68d6fe3d808494e |
| delhi-full-preview.tar.gz | 5b673dc4da4c4567b2724bbcdc4053587f210a74e445171a0aed438f8b584a70 |
| bengaluru-full.tar.gz | ea77401561e067a26becf9730337eebd7bc6905cc2b58a1926ee4d7269dfdd97 |

Local API checks returned metadata for six metrics per city and retrieved all fifteen primary map images. NDMI is a supporting index. Each Composite referenced its city's refreshed AQI timestamp. Mumbai's repeat Composite run preserved the manifest byte-for-byte, and a separate restore validated all 30 files in its full preview. The backend suite passed 243 tests with six lifecycle deprecation warnings. Frontend lint and the production build passed with existing CSS build warnings. Workflow YAML and Bash parsing passed. Hosted runner execution, hosted audit writes, reload acknowledgement, visual browser verification and replica consistency remain unverified.

## Rollout and recovery

- Before enabling the workflow, verify the protected GitHub `production` environment, Azure Login audience `api://AzureADTokenExchange`, and subject `repo:DrashithHegde/GeoSense:environment:production`. Confirm `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, OpenAQ and reload configuration, and `ingestion_runs` permissions. Use a container-scoped identity. These are requirements to verify in GitHub and Azure. The local workflow file does not establish their existence.
- Before publishing, retain the checked baseline pointer and verify all three city manifests. Approved private-versioned publication updates `bundles/latest.json`. The legacy canonical archive is outside that guarded path. Check any legacy consumers before adopting this route. Archive upload, pointer movement, replica reload and audit completion are separate operations.
- If generation fails, fix that source and repeat from the current baseline. If upload succeeded and the pointer stayed old, the staged archive can be reused if its checksum and freshness still pass. If the pointer advanced, compare its checksum with the audit record and the API loaded marker, then request a checksum-specific reload. A multi-replica app needs verification per active replica or a rollout design that refreshes every replica. An HTTP acknowledgement from one replica is evidence for that replica.
- If rollback is required, preserve both versioned archives. Verify which pointer is loaded and identify the exact known-good blob and checksum. Obtain approval, restore the verified pointer through the existing rollback tooling, then verify reload and city APIs. File replacement is atomic per file with manifests installed after assets. Disk or process failure can still interrupt a multi-city install. Check the marker and retry the exact bundle before proceeding.
- For migrations or data corruption, capture current Alembic revision and compare with the intended release. Inspect Azure point-in-time restore retention before rollout. Restore a pre-incident backup to an isolated target, verify expected row counts, PostGIS indexes, histories and vector state, then plan cutover with approval. App revision rollback alone cannot reverse a schema migration.
- For RAG recovery use the existing read-only index checker and insert-only restore procedure. [RAG incident runbook](../server/RAG_PRODUCTION_INCIDENT.md)
- For API image rollback retain the prior healthy revision and immutable image digest. Verify readiness and data checksum on a canary before traffic switching. Test liveness, readiness, all three cities, reload and corpus-backed answers before promoting a production revision.

## Final publication gate

### Consumer inventory

| Consumer | Resolution order |
|---|---|
| Current Container App IaC | Sets the private Blob account/container and an empty `DATA_BUNDLE_URL`. Declares 2–5 API replicas. This is repository configuration. Live revision configuration remains unverified. |
| Startup and authenticated reload | With private Blob configured, current code prefers `bundles/latest.json`, validates its archive checksum and installs assets before the manifests. Legacy mode can use the canonical blob if a pointer read fails, then a configured URL if private fetch fails. A startup failure can otherwise leave an old local marker. |
| Legacy deployments in DEPLOY.md | `DATA_BUNDLE_URL` can refer to a canonical Blob SAS URL and then a GitHub Release archive. These readers have their own publication lifecycle. |
| Browser | Reads the API and city image URLs. It has no direct archive dependency. |

Inventory **every traffic-serving revision** before exclusive versioned publication. Read variable names and sanitized URL hosts and paths without printing SAS queries. Confirm any remaining URL consumers separately. Migrate them by canarying the existing verified versioned pointer with `AZURE_STORAGE_ACCOUNT_URL`, `AZURE_STORAGE_CONTAINER=geosense`, and `REQUIRE_VERSIONED_BUNDLE=1`. The opt-in flag makes startup fail on a missing pointer or failed fetch. Retain the legacy archive during migration. Guarded publications and guarded rollback only move the versioned pointer. Use the prior revision and verified legacy archive for legacy-reader rollback.

### Exact runner prerequisites

- GitHub environment `production` with required reviewers, permitted release refs and prevention of self-approval where supported. Workflow permissions are `contents: read` and `id-token: write`. The Entra credential must match issuer `https://token.actions.githubusercontent.com`, subject `repo:DrashithHegde/GeoSense:environment:production`, and audience `api://AzureADTokenExchange`. Configure `AZURE_CLIENT_ID`, `AZURE_TENANT_ID` and `AZURE_SUBSCRIPTION_ID` as GitHub variables.
- Runner identity needs Blob read/write at the private `geosense` container in `azstodcij72zfek46`. Runtime identity needs read access to that same container. Runner secrets are `OPENAQ_AQI_KEY`, `ADMIN_TOKEN` and a TLS-enabled `DATABASE_URL`. `GEE_SERVICE_ACCOUNT_JSON` is for satellite jobs. Use a reachable runner and grant AQI audit role schema usage, `SELECT`, `INSERT`, and `UPDATE` on `ingestion_runs` plus sequence usage for its ID. No analytical database write privilege is needed for AQI publication. Ensure the runner can reach the live HTTPS reload endpoint.
- Live ARM revision inspection returned WinError 10054. GitHub returned 404 for the environment lookup. A 404 leaves the existence and caller permissions unresolved. Hosted authority, actual revision count, and effective role assignments are sign-off gaps.

### One-time Mumbai publication

1. On the authorized runner, record the current pointer blob name, checksum, ETag and rollback target. Compare it with the reviewed baseline. Download the versioned blob, verify the SHA-256, and confirm all city manifests. Check writer access, runner connectivity and the audit role with read-only inspection before executing. Keep the API's own AQI refresh disabled during Actions ownership.
2. From `server/`, use a clean temporary `GEOSENSE_DATA_DIR` and configure the approved Blob account, container, `BACKEND_RELOAD_URL` and existing injected credentials. Recheck that the reviewed baseline has not changed immediately before execution. The runner fetches and validates the current bundle and generates fresh Mumbai observations. It rechecks the generation before publication, packs and validates the archive, computes SHA-256, uploads privately and conditionally moves the latest pointer against the fetched baseline. Use one stable label for this operation.

   ```sh
   python scripts/run_azure_job.py --job-name manual-mumbai-aqi-approved --city mumbai --only aqi --only composite --publish --expected-base-sha256 <reviewed-baseline-sha256>
   ```

3. Record the resulting blob, SHA-256, station observation range, count and support percentage. Verify `ingestion_runs` for that job name and city. Expect successful `aqi`, `composite` and `publish` entries, with the publish entry containing the exact blob and checksum. The runner confirms one authenticated reload and checks the public AQI endpoint. This does not establish replica-wide delivery.
4. Run `az containerapp revision list -g geosense-eastasia-rg -n azapiodcij72zfek46 -o table`. Inspect traffic and use `az containerapp replica list -g geosense-eastasia-rg -n azapiodcij72zfek46 --revision <revision> -o table` for each revision receiving traffic. Use the platform's authenticated per-replica access to call that replica's local `POST /api/admin/bundle/reload?expected_sha256=<checksum>` with the injected admin token. Then verify `GET /api/ready?expected_sha256=<checksum>` returns 200 for that replica. Repeat the inventory after reload and check any new replica. The public hostname can route to the same replica repeatedly, so polling it is insufficient. Ordinary readiness probes lack a checksum target and do not automatically remove lagging replicas. If per-replica access or the checksum-aware API is unavailable, stop before publication and obtain an approved rollout that can verify each replica.
5. Verify the Mumbai AQI metadata and actual image bytes against the manifest. Click a covered point and confirm `/api/analysis/point` returns the new source timestamp. Run the read-only batch feature computation against the loaded city bundle and verify AQI coverage and source. Verify Composite records the expected AQI input timestamp. Check Delhi and Bengaluru manifests and live source timestamps for scope isolation.

### Administrator verification handoff

| Owner and resource | Read-only verification and expected result | Approval boundary |
|---|---|---|
| Repository administrator, `DrashithHegde/GeoSense` | Run `gh api repos/DrashithHegde/GeoSense/environments/production --jq .name` and `gh api repos/DrashithHegde/GeoSense/actions/workflows/scheduled-ingestion.yml --jq .state`. Expect `production` and `active`. Inspect allowed refs, reviewers and secret/variable names in Settings. Capture the results without values. | Registering a missing workflow or changing protected environment settings requires authorization. |
| Entra administrator and runner operator | In Entra inspect the existing federated credential against the issuer, subject and audience listed above. Verify token exchange by running the existing Azure Login step on an eligible ref with only a read-only follow-up. Record the run URL and login result. | New federation credentials, permissions and changes to release configuration require separate approval. Verify the remote workflow matches the reviewed prepare-only revision before dispatch. |
| Storage operator, `azstodcij72zfek46/geosense` | Using the runner principal, run `az storage blob show --account-name azstodcij72zfek46 --container-name geosense --name bundles/latest.json --auth-mode login --query properties.etag -o tsv`. Check effective inherited assignments and deny assignments at that container. Expect a readable ETag and effective Blob read/write for the runner, with read access for the API. Re-read the pointer checksum on the runner before publication. | Actual write confirmation is part of the approved Mumbai run after all gates pass. A separate production write probe or role assignment requires approval. |
| PostgreSQL operator, effective production database | Over the runner's existing TLS connection, use `psql service=geosense-audit -X -v ON_ERROR_STOP=1` with an operator-configured service entry. Verify TLS via `SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid();` and effective access via `SELECT has_table_privilege(current_user, 'ingestion_runs', 'SELECT'), has_table_privilege(current_user, 'ingestion_runs', 'INSERT'), has_table_privilege(current_user, 'ingestion_runs', 'UPDATE'), has_sequence_privilege(current_user, pg_get_serial_sequence('ingestion_runs', 'id'), 'USAGE');`. Expect all checks true and confirm no unrelated analytical table write access. | Avoid a standalone production test insert, including a rolled-back insert that consumes a sequence value. Confirm the real audit row during the approved run. New grants need approval. |
| API operator, `azapiodcij72zfek46` | Inspect active revision configuration and Key Vault secret references by name. Verify the runner receives the existing `ADMIN_TOKEN` without logging it. Inspect live OpenAPI and use the revision and replica queries in the gate. Expect the current baseline checksum on each traffic-serving replica and an approved mechanism to verify the next one. | A deployment, restart, scale change or token rotation requires separate approval. |

### Operational signals to verify

| Signal | Trigger and owner action |
|---|---|
| Ingestion freshness | Data operator inspects city AQI age and station support. Warn by 36 hours and page at expiry or after two missed expected refresh windows once scheduling is approved. Check latest job ID and source failures before considering a rerun. |
| API and database | API operator checks readiness and DB connectivity after three failed one-minute probes. Inspect PostgreSQL connection pressure, ingress and replica logs before making changes. |
| Bundle delivery | Release operator stops sign-off immediately when the published, audited or per-replica checksums differ. Use the interruption table below to decide the recovery step. |
| RAG degradation | RAG operator investigates when the deployed corpus drops below the approved passage count or both configured providers fail. Verify citation and abstention behavior before resolving the incident. |

Use the existing alert destination if configured. Operations still needs to verify delivery and ownership with a controlled exercise. Use GitHub Actions for all ingestion orchestration.

### Interruption and rollback

| Interruption | Safe next step |
|---|---|
| Generated, upload pending | Revalidate freshness and baseline. Retain and reuse the exact archive if available. |
| Uploaded, pointer pending | Read the versioned blob back using its ETag and compare the SHA-256 of the returned bytes with the reviewed archive. Retry only against the original baseline. A pointer ETag failure means another writer won. |
| Pointer advanced, reload incomplete | Stop other publishers. Check current pointer and audit phase. Reload the same checksum on each lagging replica. |
| Reload complete, audit pending | Match the pointer, replica markers and public data before reconciling the original audit row through the authorized operator. Avoid starting a new generation to repair tracking. |
| Mixed replica state | Record affected revisions and replicas. Complete exact-checksum reload or use approved guarded rollback. Restart and scale-out check the current pointer only in strict startup mode. |

Guarded rollback requires separate authorization. Verify the known-good target locally and preserve both versioned archives. The conditional rollback aborts if the current checksum differs or the target bytes fail validation. Reload the rollback checksum on every active replica and verify city APIs. A rolled-back AQI surface may legitimately be expired.

```sh
python scripts/data_bundle.py rollback --blob <known-good-blob> --sha256 <known-good-sha256> --expected-current-sha256 <failed-publication-sha256>
```

### Hosted RAG read-only sign-off

1. From an authorized host with the active revision's effective database and embedder configuration, run `python scripts/check_rag_index.py --expected-passages 2164` for the approved snapshot. This checks table access, document counts, citation fields, vector dimensions and finite nonzero norms, embedder identity and actual cosine search. Separately use a read-only SQL transaction to inspect `pg_extension` for `vector` and `pg_indexes` for the `rag_items` HNSW cosine index. Verify the runtime role can select from `rag_items` and `rag_meta`. Check active notes/passages through `/api/rag/status`.
2. Within the deployed environment, run one short synthetic JSON connectivity probe per configured provider. Record HTTP status and sanitized structured code. Exclude secrets, raw errors and corpus text from diagnostics. The last live status check reported BM25 over 59 notes and zero active document passages. Hosted provider settings and corpus table state remain unverified.
3. Exercise live Ask with one known note-backed, document-backed and mixed question and one genuinely insufficient question. Verify the answer against the actual returned citation IDs and source references. Require explicit insufficient-evidence behavior distinct from provider or retrieval failure. Use the existing 32-question set only after these checks pass. A public API response cannot establish the internal retrieval rankings.

## Master completion register

Evidence updated on 9 December 2026 (IST). The evidence column distinguishes local checks from production checks. Production changes require the relevant approval. The scoped Mumbai approval remains valid once the release gate passes.

| Workstream | Status | Evidence and verification scope | Remaining blocker and next action |
|---|---|---|---|
| Architecture audit | NOT VERIFIED | Repository workflow, startup, bundle consumers, API and data paths reviewed. Live OpenAPI differs from local source. | Azure operator inventories effective revision configuration and any legacy bundle readers. |
| Frontend production readiness | NOT VERIFIED | Local Vite bundle contains the production API origin and a Mapbox public token, with no local API origin. Earlier Edge checks covered three cities. Build emits existing CSS warnings. | Frontend operator repeats browser and mobile checks following a verified data release. |
| Backend production readiness | NOT VERIFIED | Local Docker build and network-disabled API/job import smoke passed. Local health, point, hotspots, AQI and Composite routes responded across three cities. Production health returned database `ok` and allowed the deployed frontend origin. Live OpenAPI includes reload and omits checksum-aware readiness. | Release operator verifies deployed capabilities per revision and obtains rollout approval if needed. |
| Mumbai AQI publication | BLOCKED | Live API reports expired and unavailable. Last verified private pointer SHA-256 is `d0e8473f4117ed6fac469c1b3f1d2ac60295ce7b0a3dccff2907d0a7f64d42aa`. The reviewed publication did not run. | Authorized runner operator verifies all prerequisites above, then fetches fresh observations, validates artifacts and rechecks the baseline immediately before the approved publish. |
| Delhi AQI state verification | VERIFIED | Live API reports expired and unavailable. Last source was more than 48 hours old. | Restoring coverage requires separate Delhi publication approval and a successful fresh-source run. |
| Bengaluru AQI state verification | VERIFIED | Live API reports expired and unavailable. Last source was more than 48 hours old. | Restoring coverage requires separate Bengaluru publication approval and a successful fresh-source run. |
| Satellite ingestion | NOT VERIFIED | Real isolated Mumbai downloads produced NDVI, NDMI and Water Health from 19 Sentinel-2 scenes and LST from 10 Landsat scenes. Corrected Landsat retained 841,251 valid temperatures from 26.10 to 47.34 °C. The runner now uses the NDMI manifest for the index job and compares recent scene times against the previous exclusive composite window end. | Ingestion operator verifies the remaining cities' raster jobs and independent cloud execution before any approved publication. |
| GEE integration | NOT VERIFIED | The local job preflight delegated authentication to the existing Earth Engine client, then found new Sentinel-2 and combined Landsat scenes in Mumbai (19 and 14), Delhi (16 and 14) and Bengaluru (9 and 5). | Actions operator verifies runner-side service-account authentication, project access and export behavior. |
| Composite dependencies | NOT VERIFIED | Local tests cover stale or changed AQI invalidation. The publication gate requires the generated Composite to reference the fresh AQI timestamp. An isolated Mumbai rebuild from actual NDVI, Water Health and corrected LST exports produced 834,933 pixels using heat and surface inputs. The isolated directory had no AQI and all valid pixels used two inputs. | Verify published Composite dependencies and served bytes per city after the approved release. |
| GitHub Actions workflow | BLOCKED | Local workflow YAML and embedded `bash -n` checks passed. Ingestion is manual-only. GitHub environment and workflow lookups returned 404 from available context. | Repository administrator verifies eligible ref, protected environment, workflow registration and the presence of required settings by name. |
| Azure OIDC | BLOCKED | Local workflow declares `id-token: write`; federation and actual token exchange are unverified. | Entra and GitHub administrators inspect the existing production subject and run a read-only workflow probe on an eligible ref. |
| Blob publication | NOT VERIFIED | Private production pointer read previously succeeded. The runner checks the four staged AQI artifact hashes, then verifies the ETag-pinned uploaded archive before moving the pointer. | Storage administrator confirms effective private container write access for the authorized runner. |
| Bundle idempotency | VERIFIED | Local publication tests exercise an identical replay, conditional pointer writes and corrupt bytes. | Confirm the equivalent behavior as part of the authorized cloud release. |
| Legacy bundle compatibility | NOT VERIFIED | Existing canonical and versioned readers are documented above. Guarded publication updates the versioned pointer. | Azure operator identifies any serving revision using a canonical URL before publishing. |
| Authenticated reload | BLOCKED | Local checksum handshake and authorization tests. Active deployment does not advertise the checksum argument. Runtime admin token is unavailable in this session. | Use secure runner injection and verify the effective deployed contract. A rollout needs separate approval. |
| Replica consistency | BLOCKED | Local readiness takes an expected SHA-256. Live endpoint absent from OpenAPI; revision query previously reset with WinError 10054. | Operator with app, revision and replica read access and authorized console access verifies every traffic-serving replica, then checks restart/scale discovery without an unapproved restart. |
| Database integrity | NOT VERIFIED | Local read-only checks found Alembic `20261125_0009`, PostGIS 3.4.3, pgvector 0.8.6 and 8,287 Mumbai, 17,004 Delhi and 8,229 Bengaluru analytical cells. | Database operator verifies deployed schema, constraints and integrity over the existing private route. |
| Database audit logging | BLOCKED | Local `ingestion_runs` exists and is tested. Hosted TCP 5432 timed out and no production DSN was injected. | Database operator verifies TLS, schema/sequence privileges and row-level audit read/write for the existing runner identity. |
| Database performance | NOT VERIFIED | Local cosine vector search verified with real indexed data. | Database operator captures representative hosted query plans and timings; review pooling against observed peak demand. |
| RAG retrieval | NOT VERIFIED | Local readiness verified 2,164 valid 384-dimensional document vectors and real pgvector cosine search. The 32 assistant-judged questions ran against a fresh local manifest because two retrieval code hashes differed from the frozen manifest. Across 22 answerable questions, combined BM25 scored Recall@5 29.5% and MRR@5 0.291, dense scored 47.3% and 0.513, and hybrid scored 34.8% and 0.424. The retrieval gate abstained on zero of ten insufficient questions in all three combined modes. Live API reports 59 notes, zero passages and no active vector store. | RAG operator verifies hosted index and provider behavior separately. Use independently reviewed judgments and test grounded answers and abstention before sign-off. |
| RAG generation providers | BLOCKED | Existing evidence safeguards and fallback tests are local. Hosted provider credentials and actual failure codes remain unverified. | RAG operator runs a single synthetic probe per provider from the deployed environment and a grounded Ask/abstention check. |
| API security | NOT VERIFIED | Local admin authentication, expected-checksum validation and sanitized diagnostics covered by tests. | Azure operator confirms live trusted origins, administrative protections, ingress behavior and request limits. |
| Dependency security | NOT VERIFIED | Compatible npm fixes reduced the full audit from 15 dependency findings to two in Vite/esbuild. `npm audit --omit=dev` returned zero. The frontend production build uses Vite, and the local container serves Vite in development mode. | Frontend maintainer tests a supported Vite upgrade with its React plugin, then rebuilds the release image under separate rollout approval. Keep Vite development and preview servers off public ingress. |
| Secret management | NOT VERIFIED | Workflow uses named injected credentials. Tracked paths checked for local dotenv and service-account JSON filenames without reading their values. | Secret owner verifies binding, scope, expiry and rotation policy through GitHub/Key Vault without disclosing values. |
| Identity and permissions | BLOCKED | Existing GitHub identity can read the repo but lacks admin access; the Azure app's effective grants remain unverified. | Administrators inspect existing grants. Request separate approval for any missing grant or new identity. |
| Monitoring and logging | NOT VERIFIED | Local operational status, readiness, per-step ingestion audit and sanitized failure diagnostics. | Azure operator verifies production log collection, retention and correlation from publication through replica readiness. |
| Alerts | NOT VERIFIED | No production alert delivery or ownership verified. | Operations owner verifies existing rules for expired AQI, missed publication, checksum divergence, failed audits and provider degradation, then tests delivery when authorized. |
| Backups | BLOCKED | Versioned bundle paths and prior pointer available; actual Azure backup and storage settings unverified. | Storage and database operators inspect retention, soft delete, Blob versioning and PITR availability through read-only access. |
| Disaster recovery | NOT VERIFIED | Local fixture drill rejected an incorrect archive checksum and restored the validated prior archive using the original pointer ETag. Tests cover missing assets and invalid pointers. | Operations owner verifies hosted backup settings and times an isolated database restore. Production restore requires separate approval. |
| Backend tests | VERIFIED | Project virtual environment: `python -m pytest -q -rs -p no:cacheprovider` with an isolated temp directory and the existing PostgreSQL container returned 241 passed, zero skipped. ReportLab restored execution of the PDF-backed corpus tests. FastAPI emitted eight lifecycle deprecation warnings. | Run cloud integration checks after access is available. |
| Frontend tests | NOT VERIFIED | `npm run lint` passed with no warnings. `npm run build` passed with existing CSS warnings. The generated bundle embeds the production API URL and a Mapbox public token, with no local API origin. | Frontend owner completes a current browser walkthrough against released data. |
| Civilian layer explanations and mitigation | NOT VERIFIED | Local guards test grounding, evidence and allowed citations. Existing UI distinguishes unavailable layers and provides units and legends. | Product operator exercises city/layer switching, stale AQI, NoData and historical comparisons in a browser. Sample one grounded mitigation and one unsupported question per city, check their cited evidence and confirm the AQI label identifies spatial estimates. |
| Integration tests | NOT VERIFIED | Real local PostgreSQL/PostGIS/pgvector and GEE collection access; Blob race/corruption and reload fixture tests. | Complete real runner-to-Blob-to-database-to-replica chain and live browser checks. |
| Performance checks | NOT VERIFIED | Local single-run `EXPLAIN (ANALYZE, BUFFERS)` for the latest Isolation Forest snapshot read 7,869 Mumbai rows in 618 ms, 16,933 Delhi rows in 126 ms and 8,050 Bengaluru rows in 53 ms. These timings exclude HTTP handling and are not a load test. | Establish representative production endpoint latency, cache behavior, and concurrent analysis limits before sign-off. |
| Documentation and runbooks | VERIFIED | This register, runner prerequisites, verification steps and recovery runbook are maintained together. | Operations owner attaches production drill and verification evidence here. |
| Production sign-off | BLOCKED | Local hardening is in place. Live Mumbai remains expired and no new version, audit ID or serving-replica checksum exists for the approved release. | Complete the Mumbai gate, production RAG verification, alerting and backup/recovery checks; obtain separate approvals where indicated. |

For recovery planning, the operations owner should verify that the last good data bundle can be restored from its prior checksum and establish separate database RPO and RTO from hosted retention and a timed restore drill. Database RPO and RTO have yet to be measured. Use the Blob and PostgreSQL operators for restoring artifacts and data and the Container Apps release operator for runtime verification. After an approved recovery, record the pointer, audit state, replica markers, and actual city responses before closing the incident.

**Decision: NO-GO for production publication and sign-off.** The deployed API still lacks the checksum-aware reload contract and `/api/ready`. ARM reset during TLS and the current GitHub identity received 404 for both the protected environment and workflow lookup. Establish the authorized runner and verify all serving replicas before starting Mumbai acquisition for release. Escalate any required rollout separately. RAG recovery, schedules and additional city releases also require separate approval.
