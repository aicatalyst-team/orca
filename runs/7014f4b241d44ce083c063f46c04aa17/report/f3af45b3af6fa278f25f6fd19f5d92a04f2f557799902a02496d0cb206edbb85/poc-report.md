# PoC Report: Orca headless server on OpenShift

## 1. Executive summary

AutoPoC evaluated [Orca](https://github.com/stablyai/orca) v1.4.316, an open
source workspace manager for coding agents, as an exploratory fit for
OpenShift AI. The goal was to show that Orca's official headless Linux server
can run as a private, restricted workload on OpenShift and manage isolated Git
working copies for parallel tasks through its CLI.

The server reached ready status in one restricted pod and all
five captured validation checks passed on the first attempt. The deployment
binds only to loopback, has pairing disabled and has no Service or Route. No
coding agent or model ran inside Orca, so this PoC validates the workspace
layer. Agent behaviour remains untested.

## 2. Project analysis

- **Repository**: `https://github.com/stablyai/orca` (MIT), release `v1.4.316`
- **Fork with OpenShift changes**:
  [`aicatalyst-team/orca`, `autopoc/orca-server`](https://github.com/aicatalyst-team/orca/tree/autopoc/autopoc/orca-server)
- **What it does**: Orca runs CLI coding agents in parallel, each in its own Git
  worktree, with review and orchestration features. Besides the Electron desktop
  app, it ships a headless Linux server bundle (`orcad` on a bundled Node
  runtime plus the `orca-ide` CLI) that keeps repositories, worktrees and
  terminals on a server.
- **Classification**: infrastructure (no GPU, model or inference server)

| Component | Language | Build system | ML workload | Port |
|---|---|---|---|---|
| orca-server | TypeScript | Official prebuilt release bundle (`orca-server-linux-x64.tar.gz`) | No | 6768 (loopback only) |

The desktop app, mobile app and documentation site were out of scope. The PoC
checks the official release bundle against its pinned SHA-256 during the image build.

## 3. PoC objectives

1. Run the Orca server on OpenShift under the default `restricted-v2` SCC with
   an arbitrary UID and no credentials.
2. Confirm the CLI reaches the running server and that the server listens only
   on loopback.
3. Register a repository and create an isolated task worktree through Orca.
4. Run a command in an Orca-managed terminal inside that worktree, record a
   review note and status, then remove the worktree cleanly.

**Relevance to OpenShift AI**: the strategy question is whether coding-agent
workspaces can be run as governable platform workloads. The AutoPoC evaluation
scored the fit at 70/100 (strategy area: agentic AI; relationship: validates
the platform story).

**Infrastructure identified**: one small Deployment, temporary storage only, no
GPU, no PVC, no LLM endpoint, no ingress. Tests run through `oc exec`.

## 4. Pipeline execution

```mermaid
%%{init: {'theme': 'base', 'themeVariables': {'primaryColor': '#EE0000', 'primaryTextColor': '#fff', 'primaryBorderColor': '#A30000', 'lineColor': '#6A6E73', 'secondaryColor': '#F0F0F0', 'tertiaryColor': '#0066CC'}}}%%
graph LR
    A[1 Intake ✅] --> B[2 Evaluate ✅ 70/100]
    B --> C[3 Fork ✅]
    C --> D[4 PoC plan ✅ 5 scenarios]
    D --> E[5 Containerize ✅ UBI 9]
    E --> F[6 Build ✅]
    F --> G[7 Deploy ✅]
    G --> H[8 Apply ✅ 1 probe fix]
    H --> I[9 Execute ✅ 5/5]
    I --> J[10 Report]
```

| Phase | Result |
|---|---|
| Intake | Sparse clone of tag `v1.4.316` (commit `2c4d638`); one deployable component identified. Upstream agent instruction files were treated as data and not executed. |
| Evaluate | 70/100. Strengths: headless server bundle, worktree isolation, scriptable CLI with JSON output, loopback bind and `--no-pairing`, MIT licence. |
| Fork | Changes kept on the `autopoc` branch of the public fork. |
| PoC plan | Infrastructure PoC with five CLI/exec scenarios. Scenario 5 was extended to cover a managed terminal after CLI exploration, before any captured run. |
| Containerize | `Dockerfile.ubi` on `registry.access.redhat.com/ubi9/ubi`, installs the pinned release after checking its SHA-256, runs as a non-root arbitrary UID. |
| Build | OpenShift Docker binary build inside the test project; first build succeeded, no build retries. |
| Deploy | ImageStream, BuildConfig and one Deployment. No Service, Route, Secret or PVC. |
| Apply | First rollout: the server started, but the readiness probe failed because `ss` is not on `PATH` in the image. AutoPoC replaced the probe with a `/proc/net/tcp` check; the second rollout became ready (one deploy retry). |
| PoC execute | `poc_test.py` ran the five scenarios through `oc exec`; 5 passed, 0 failed. |

## 5. Test results

All results come from the single captured execution; no test was rerun for
this report.

| Scenario | Status | Duration | Details |
|---|---|---|---|
| serve-flags-help | ✅ PASS | 1.2s | `orca-ide` reports 1.4.316; `serve --help` lists `--bind`, `--port`, `--no-pairing` |
| server-status | ✅ PASS | 0.6s | `status --json`: runtime ready, reachable, connected; port 6768 listening only on `127.0.0.1` |
| repo-add | ✅ PASS | 1.2s | Disposable Git fixture registered (kind `git`) and returned by `repo list` |
| worktree-create | ✅ PASS | 1.9s | Worktree on a new `autopoc/poc-task-<id>` branch from `main`, listed by Git and Orca; untracked file stayed out of the main checkout |
| worktree-terminal-lifecycle | ✅ PASS | 4.8s | Orca terminal ran `git status` in the worktree and showed the task branch; review note and `in-review` status read back; terminal closed; worktree removed and absent from Git |

**Total**: 5/5 passed on attempt 1. Durations show elapsed time per scenario, including multiple CLI calls.
The run did not measure throughput or concurrency.

All five portable checks also passed in a separate run with the namespace supplied
through `ORCA_NAMESPACE`. The evidence bundle covers the original run.

To repeat the checks against your own deployment:

```bash
export ORCA_NAMESPACE="${ORCA_NAMESPACE:?Set the target project first}"
oc exec deploy/orca-server -n "$ORCA_NAMESPACE" -- orca-ide --version
oc exec deploy/orca-server -n "$ORCA_NAMESPACE" -- orca-ide status --json
oc exec deploy/orca-server -n "$ORCA_NAMESPACE" -- orca-ide repo list --json
```

Repository, worktree and terminal steps follow the same pattern with
`orca-ide repo add`, `worktree create|set|show|rm` and
`terminal create|read|close`, using `--json` output.

## 6. Infrastructure deployed

```mermaid
%%{init: {'theme': 'base', 'themeVariables': {'primaryColor': '#EE0000', 'primaryTextColor': '#fff', 'primaryBorderColor': '#A30000', 'lineColor': '#6A6E73', 'secondaryColor': '#F0F0F0', 'tertiaryColor': '#0066CC'}}}%%
graph TD
    U[Operator / test script] -- oc exec --> P
    subgraph NS[Test project: no Service, no Route]
        BC[BuildConfig + ImageStream] --> D[Deployment orca-server, 1 replica]
        D --> P[Pod: orca-ide serve<br/>127.0.0.1:6768, --no-pairing]
        P --- V1[(emptyDir orca-home 2Gi)]
        P --- V2[(emptyDir scratch 512Mi)]
    end
```

| Item | Value |
|---|---|
| Namespace | An existing OpenShift project |
| Image | UBI 9 with Orca server 1.4.316, built in-cluster, deployed by digest |
| Resources | ImageStream, BuildConfig, Build, Deployment |
| Network exposure | None. The server binds `127.0.0.1:6768`; access is only through `oc exec` |
| Security context | `restricted-v2` SCC, arbitrary UID, non-root, all capabilities dropped, no privilege escalation, `RuntimeDefault` seccomp |
| Service account token | Not mounted (`automountServiceAccountToken: false`) |
| Credentials | None mounted; pairing disabled |
| `/etc/passwd` | Group write removed before build; verified read-only at runtime |
| Requests / limits | 250m CPU, 512Mi memory / 1 CPU, 2Gi memory |
| Storage | emptyDir only (2Gi home, 512Mi scratch); state is lost when the pod is replaced |
| Probes | Readiness: loopback listener in `/proc/net/tcp`; liveness: Orca process present |

The AutoPoC worker ran separately from the Orca workload. Build and deployment
instructions that take the namespace from `ORCA_NAMESPACE` are in the
[`autopoc/orca-server`](https://github.com/aicatalyst-team/orca/tree/autopoc/autopoc/orca-server)
directory of the fork.

## 7. Recommendations

**Readiness** The results support further exploration. The server mode is
beta and Orca releases very often; most user-facing value is in the desktop
client.

**Performance**: not measured. This PoC made no throughput, latency or
concurrency claims.

**Security**:

- Git worktrees isolate working copies only. They are **not** a security
  boundary between tasks; all worktrees share the pod's filesystem and user.
  Use separate pods or namespaces where tenants need isolation.
- Keep loopback binding and `--no-pairing` unless a reviewed, authenticated
  access path is added. Exposing the runtime port was not tested.
- The server warns that its temporary profile stores credentials unencrypted.
  None were provided here; any real provider sign-in needs a Secret-backed and
  reviewed design.

**Scalability**: one replica with `Recreate` strategy and local state. Orca
keeps state on the server, so horizontal scaling is not straightforward.

**Next steps**:

1. Add a PVC for the Orca home directory and test restart persistence.
2. Run a real agent CLI in a worktree against an OpenShift AI model endpoint,
   with credentials from a Secret.
3. Evaluate pod-per-task or namespace-per-task isolation for multi-user use.
4. Test an authenticated client connection path (for example, an
   OAuth-protected proxy) before any exposure beyond the pod.
5. Track upstream releases and pin a tested version.

## 8. Open Data Hub / OpenShift AI considerations

- **Relevant components**: none of KServe, ModelMesh or Data Science Pipelines
  is required by this PoC. The natural integration is a model served by
  OpenShift AI (for example, through KServe with an OpenAI-compatible API) as
  the backend for agents that run in Orca worktrees.
- **Migration path**: the current manifests are plain OpenShift resources. A
  next step is to package Orca as a workbench-style image or a per-user
  Deployment with a PVC, managed alongside data science projects.
- **Platform features to use**: namespace quotas and network policies for
  tenant limits, Secrets for agent credentials, and OpenShift AI model serving
  for in-cluster inference.

## 9. Appendix

**Artifacts** (on the `autopoc` branch of the fork and in the AutoPoC artifact
history):

- `autopoc/orca-server/Dockerfile.ubi`, `autopoc/orca-server/entrypoint.sh`
- `kubernetes/orca-server-build.yaml`, `kubernetes/orca-server-deployment.yaml`
- `poc_test.py` (five scenarios)
- PoC plan and RHOAI evaluation documents

**Errors and retries**:

| Phase | Issue | Resolution |
|---|---|---|
| Apply | Readiness probe used `ss`, which is not on `PATH` in the image; the server itself had started | Probe changed to a `/proc/net/tcp` loopback check; one deploy retry |

Build retries: 0. Deploy retries: 1. Test attempts: 1 per scenario.

## Live use-case recording

AutoPoC recorded a private narrated demo on the deployed server. Six chapters follow a disposable task through server setup, repository registration, worktree creation, terminal use, review handoff and cleanup. The recording uses a helper to summarize live Orca CLI output. The CLI flags check ran separately.

The independent reviewer recommended showing raw CLI output and distinguishing the single demonstrated worktree from potential parallel use. Neither automated edit passed the comparison with the first cut. The demo verdict is advisory and leaves the captured test results unchanged.
