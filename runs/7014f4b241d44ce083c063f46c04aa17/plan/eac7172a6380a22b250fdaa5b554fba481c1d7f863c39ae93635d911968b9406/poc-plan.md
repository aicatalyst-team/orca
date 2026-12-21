# PoC Plan: orca

## Project Classification
- **Type:** `infrastructure` (headless agent-workspace server + CLI; `deployment` model, loopback-only port)
- **Release under test:** Orca `v1.4.316` (commit `2c4d6387ff75d332e5c5189f6b1e575cd877dfef`)
- **Artifact under test:** official headless Linux server bundle `orca-server-linux-x64.tar.gz`
  (SHA-256 `f78927d4d2a484f7747e6ccf1ddae3c682527e6c8d2ce56a5156a6b52eba9d19`): orcad on a bundled
  Node runtime and the `orca-ide` CLI. No source build, no desktop (Electron) packages.
- **Key Technologies:** TypeScript/Node (orcad), Git worktrees, local RPC between CLI and runtime.
- **ODH Relevance:** Coding agents are an emerging AI workload. Orca's server mode keeps agent
  workspaces (repositories, isolated Git worktrees, terminals, sessions) on a central host. Proving
  it runs as an unprivileged OpenShift workload is the first step toward hosting agent workspaces
  next to OpenShift AI model endpoints (Agentic AI strategy area: `agent-runtime`,
  `developer-experience`).

## PoC Objectives
1. Run the official Orca server bundle on OpenShift under the `restricted-v2` SCC with an arbitrary
   UID, no service-account token, no credentials and `emptyDir` workspace storage.
2. Start `orca-ide serve --bind 127.0.0.1 --port 6768 --no-pairing` so the runtime is reachable only
   inside the pod: no Service, no Route, no pairing URL.
3. Show the CLI can independently query the live runtime (`orca-ide status --json`).
4. Exercise Orca's core workspace features against a disposable local Git fixture: register a
   repository and create an isolated Git worktree, then verify both through Orca and through Git.
5. Exercise the worktree lifecycle: run a command in an Orca-managed terminal inside the worktree,
   write a checkpoint comment, read it back and remove the worktree.

## Scope and Exclusions
- In scope: server start-up, CLI ↔ runtime RPC, repository registration, worktree create/set/show/rm,
  Orca-managed terminals inside a worktree.
- Out of scope (not tested): agent launches (need provider sign-in), bots, Orca Cloud/relay,
  pairing of desktop or mobile clients, browser panes, automations, GitHub/Linear integrations,
  persistence across pod restarts (no PVC), multi-user use.

## Infrastructure Requirements
- **Namespace:** `${NAMESPACE}` (pre-provisioned; no new namespaces)
- **Build:** OpenShift Docker-strategy binary build `orca-server` → ImageStream `orca-server` in the
  integrated registry; small isolated build context (Dockerfile and entrypoint; the bundle is downloaded and
  checksum-verified during the build).
- **Resource Profile:** small/medium — requests 250m CPU / 512Mi, limits 1 CPU / 2Gi.
- **GPU Required:** no
- **Persistent Storage:** none (`emptyDir` for `HOME`, XDG dirs, Orca data and fixtures)
- **Sidecar Containers:** none
- **LLM API:** not used (`needs_llm_api: false`)

## Test Scenarios
All scenarios run through `oc exec deploy/orca-server -n ${NAMESPACE} -- ...` inside the pod, recorded
by the AutoPoC `AttemptRecorder` and run through `capture-execution`.

### Scenario 1: serve-flags-help
- **Description:** CLI help is available and `serve` supports the flags used by the deployment.
- **Type:** cli
- **Input:** `orca-ide --help`, `orca-ide serve --help`, `orca-ide --version`
- **Expected:** exit 0; serve help lists `--bind`, `--port` and `--no-pairing`; version is 1.4.316.
- **Timeout:** 60s

### Scenario 2: server-status
- **Description:** The CLI independently reaches the running runtime (not just a log line).
- **Type:** exec
- **Input:** `orca-ide status --json`; also confirm the runtime listens only on `127.0.0.1:6768`.
- **Expected:** exit 0, JSON shows a reachable/ready runtime; no non-loopback listener on 6768.
- **Timeout:** 90s

### Scenario 3: repo-add
- **Description:** Register an isolated, disposable Git repository created in `emptyDir`.
- **Type:** exec
- **Input:** `git init` fixture with one commit; `orca-ide repo add --path <fixture> --json`;
  `orca-ide repo list --json`
- **Expected:** exit 0; returned repo id; fixture path appears in `repo list`.
- **Timeout:** 90s

### Scenario 4: worktree-create
- **Description:** Create an isolated Git worktree for a new task through Orca.
- **Type:** exec
- **Input:** `orca-ide worktree create --repo id:<repoId> --name <task> --setup skip --json`
- **Expected:** exit 0; worktree path exists; `git worktree list` in the fixture shows it on a new
  branch; `orca-ide worktree list --json` shows it; a file written in the worktree does not appear
  in the main checkout.
- **Timeout:** 120s

### Scenario 5: worktree-terminal-lifecycle
- **Description:** Run a command in an Orca-managed terminal inside the new worktree, record a
  checkpoint comment and status, read them back, then close the terminal and remove the worktree.
- **Type:** exec
- **Input:** `orca-ide terminal create --worktree path:<wt> --command ...`, `orca-ide terminal read`,
  `orca-ide worktree set --comment ... --workspace-status in-review`, `orca-ide worktree show`,
  `orca-ide terminal close`, `orca-ide worktree rm --force`
- **Expected:** terminal output shows the worktree's own branch; comment/status returned by `show`;
  after `rm`, Git no longer lists the worktree and its directory is gone.
- **Timeout:** 150s

## Dockerfile Considerations
- Base: `registry.access.redhat.com/ubi9/ubi` + `git`, `tar`, `gzip`, `procps-ng`, `iproute`,
  `which`, `findutils` from UBI repositories.
- Download the pinned release URL, verify SHA-256 before extraction, `tar --strip-components=1`
  into `/opt/orca-server`, add the bundled bin directory to `PATH`.
- `HOME=/tmp/orca-home`, `XDG_*` under it; group-0 writable; final `USER 1001`.
- No credentials in the image; no build secrets.

## Deployment Considerations
- `Deployment` `orca-server`, 1 replica, image from the ImageStream.
- `automountServiceAccountToken: false`; container `allowPrivilegeEscalation: false`, drop ALL,
  `runAsNonRoot: true`, `seccompProfile: RuntimeDefault`; no `runAsUser` (SCC assigns UID).
- No env from Secrets, no ConfigMaps with credentials; `emptyDir` mounted at `/tmp/orca-home`.
- No Service and no Route: the runtime binds `127.0.0.1` only; tests use `oc exec`.
- Readiness checks the loopback socket in `/proc/net/tcp`. Liveness checks the process. The test checks runtime status through the CLI.
