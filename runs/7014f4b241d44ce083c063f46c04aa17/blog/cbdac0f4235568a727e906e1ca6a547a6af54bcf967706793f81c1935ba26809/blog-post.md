# Running Orca's coding workspaces in a private OpenShift pod

Can a team create a task branch, change a file, and hand it off for review without exposing a workspace server outside its pod? We tested that workflow with [Orca](https://github.com/stablyai/orca) on Red Hat OpenShift. All five checks passed after one fix to the readiness probe.

## What is Orca?

Orca runs CLI coding agents in parallel, each in its own Git worktree, with review and orchestration on top. Alongside its desktop app, the project ships a Linux server bundle containing `orcad` on a bundled Node runtime plus the `orca-ide` CLI. The server keeps repositories, worktrees, and terminals in one place, and the CLI drives it with JSON output.

We tested release v1.4.316 (MIT license).

## Why it matters for OpenShift AI

Red Hat OpenShift AI already gives teams model serving and governed projects. If agents are going to run against those models, the workspaces they edit code in need the same treatment: quotas, isolation, and no surprise network exposure. Our question was narrow. Can Orca's server live inside an OpenShift project under default restrictions and still do its core job?

This PoC tested the workspace layer. We ran the CLI and Git without connecting an agent or model to Orca.

## Setting up for deployment

We started from the release tag and found one deployable component: the server bundle. The desktop app, mobile app, and docs site were out of scope. We used the official prebuilt bundle and checked its pinned SHA-256 at build time.

The plan had five checks, all driven through `oc exec`, because we didn't want any Service or Route.

## Containerizing for OpenShift

The image is based on Red Hat Universal Base Image 9. It installs `git`, `procps-ng`, and a few tools, downloads the pinned bundle, verifies the checksum before extracting, and runs as a non-root user. OpenShift assigns an arbitrary UID at runtime, so the Deployment points `HOME` and the XDG directories at an emptyDir volume the pod can write to.

One detail is worth calling out. A common pattern for arbitrary UIDs makes `/etc/passwd` group-writable so an entrypoint can add a user entry. We removed that group write before the build and confirmed the file is read-only at runtime.

## Deploying to the cluster

We built the image in-cluster with an OpenShift binary build and deployed a single replica:

```mermaid
%%{init: {'theme': 'base', 'themeVariables': {'primaryColor': '#EE0000', 'primaryTextColor': '#fff', 'primaryBorderColor': '#A30000', 'lineColor': '#6A6E73', 'secondaryColor': '#F0F0F0', 'tertiaryColor': '#0066CC'}}}%%
graph TD
    U[Operator or test script] -- oc exec --> P
    subgraph NS[Test project: no Service, no Route]
        D[Deployment orca-server] --> P[Pod: orca-ide serve on 127.0.0.1:6768, pairing off]
        P --- V1[(emptyDir home 2Gi)]
        P --- V2[(emptyDir scratch 512Mi)]
    end
```

The container starts the server with:

```
orca-ide serve --bind 127.0.0.1 --port 6768 --no-pairing
```

The pod runs under the `restricted-v2` SCC with all capabilities dropped, no privilege escalation, and `RuntimeDefault` seccomp. It doesn't mount a service account token or any credentials. Requests are 250m CPU and 512Mi memory, with limits of 1 CPU and 2Gi.

The server started fine, but our readiness probe called `ss`, which isn't on the `PATH` in the image. We replaced it with a check for the loopback listener in `/proc/net/tcp`:

```
grep -q ' 0100007F:1A70 00000000:0000 0A ' /proc/net/tcp
```

The second rollout succeeded. You can inspect both probes in the [Deployment manifest](https://github.com/aicatalyst-team/orca/blob/autopoc/kubernetes/orca-server-deployment.yaml).

## Running the PoC tests

A test script, `poc_test.py` in the fork, ran five scenarios against the live pod. Every one passed on its first attempt:

| Scenario | Result | What it showed |
|---|---|---|
| serve-flags-help | Pass | Version 1.4.316; `serve` supports `--bind`, `--port`, `--no-pairing` |
| server-status | Pass | Runtime ready and connected; port 6768 bound only to loopback |
| repo-add | Pass | A disposable Git repository registered and listed |
| worktree-create | Pass | New task branch from `main`; a new file stayed out of the main checkout |
| worktree-terminal-lifecycle | Pass | An Orca terminal ran `git status` in the worktree; review note and `in-review` status read back; worktree removed |

To repeat the basic checks on your own deployment:

```
export ORCA_NAMESPACE="${ORCA_NAMESPACE:?Set the target project first}"
oc exec deploy/orca-server -n "$ORCA_NAMESPACE" -- orca-ide --version
oc exec deploy/orca-server -n "$ORCA_NAMESPACE" -- orca-ide status --json
```

The last two scenarios cover the part that matters most for agents, the task lifecycle:

```mermaid
%%{init: {'theme': 'base', 'themeVariables': {'primaryColor': '#EE0000', 'primaryTextColor': '#fff', 'primaryBorderColor': '#A30000', 'lineColor': '#6A6E73', 'secondaryColor': '#F0F0F0', 'tertiaryColor': '#0066CC'}}}%%
sequenceDiagram
    participant T as Test script (oc exec)
    participant O as orca-ide / orcad
    participant G as Git
    T->>O: worktree create (from main)
    O->>G: new branch and worktree
    T->>O: terminal create, run git status
    O-->>T: task branch shown
    T->>O: worktree set comment, status in-review
    O-->>T: comment and status read back
    T->>O: terminal close, worktree rm
    O->>G: worktree removed
```

These checks establish functional behavior. We did not benchmark latency or throughput.

## What we learned

The unmodified release bundle ran under default restrictions once the image and Deployment handled arbitrary UIDs. That was the main thing we wanted to know.

We bound the server to loopback, disabled pairing and created no Service or Route. We configured no network path into the server, and we didn't test exposing it.

Worktrees aren't a security boundary. They keep task changes apart, but every worktree shares the pod's filesystem and user. If you need tenant isolation, look at a pod or project per user or task.

The pod stores its state on temporary volumes. Replacing the pod loses the workspaces. A persistence test would require durable storage. Orca's server mode is also beta with frequent releases, so pin a version you've tested.

## Try it yourself

Follow the [build, deployment, and test instructions](https://github.com/aicatalyst-team/orca/tree/autopoc/autopoc/orca-server). Set `ORCA_NAMESPACE` to your own test project. The [PoC report](https://github.com/aicatalyst-team/orca/blob/autopoc-artifacts/runs/7014f4b241d44ce083c063f46c04aa17/report/f3af45b3af6fa278f25f6fd19f5d92a04f2f557799902a02496d0cb206edbb85/poc-report.md) includes the captured results and limitations.

A follow-up experiment could connect an agent in a worktree to a model served by OpenShift AI, then verify that the task survives pod replacement with persistent storage.
