# RHOAI Fitness Evaluation: Orca (stablyai/orca v1.4.316)

- **Strategy:** Red Hat AI 2026 (`redhat-ai-2026`, version 2026-04-29)
- **Source:** https://github.com/stablyai/orca, release `v1.4.316`, commit `2c4d6387ff75d332e5c5189f6b1e575cd877dfef`
- **Evaluated target:** the official headless Linux server bundle (`orca-server-linux-x64.tar.gz`: orcad on a bundled Node runtime plus the `orca-ide` CLI). The Electron desktop app, mobile app and cloud bots are out of scope.
- **Total score:** 70 / 100
- **Relationship:** `validates-platform-story`
- **Strategy area:** Agentic AI
- **Capability labels:** `agent-runtime`, `developer-experience`

## Summary

Orca is an MIT-licensed "agent IDE" that runs any terminal coding agent (Claude
Code, Codex, OpenCode and others) inside parallel, isolated Git worktrees, with
orchestration, review and automation on top. Its headless server mode keeps
projects, worktrees, terminals and agent sessions on a server host and exposes
everything through a scriptable CLI. That makes it a candidate for running
coding-agent workspaces as governed, always-on OpenShift workloads instead of
on individual laptops.

## Scores

| Dimension | Score (0-20) | Reasoning |
|---|---|---|
| audience_value | 15 | Platform teams evaluating agentic developer tooling get a concrete, open-source way to host many isolated agent workspaces centrally. |
| strategic_alignment | 14 | Directly in the Agentic AI area (agent runtime, developer experience). It does not use Llama Stack, MCP serving or model inference by itself. |
| strategy_fit | 14 | "Helps agents behave like governable platform workloads rather than isolated local demos" is exactly the server-mode story; but much of Orca's value is in the desktop UI. |
| platform_leverage | 12 | Runs as an unprivileged container with an arbitrary UID on OpenShift; agent CLIs could point at OpenShift AI-served models. No native integration with OpenShift AI components today. |
| demo_potential | 15 | Worktree creation, repository registration and live server status are visible in a terminal; agent runs need provider sign-in, which this PoC excludes. |

## Strengths

- Official headless Linux server bundle (about 68 MB) with no desktop dependencies; container-friendly.
- Git worktree isolation lets several agents (or humans) work on one repository in parallel on separate branches.
- Repository and worktree operations are scriptable through the `orca-ide` CLI with `--json` output, so it fits automation and pipelines.
- Loopback binding and `--no-pairing` allow a private, no-ingress deployment.
- MIT license; works with many agent CLIs, including ones that can target self-hosted OpenAI-compatible endpoints.

## Risks

- Beta "Remote Orca Server" feature; very fast release cadence (daily) may change CLI behaviour.
- Most user-facing value (chat, review, browser panes) lives in the desktop client, which the server bundle lacks.
- Agents, bots and Orca Cloud features need external provider accounts and sign-in; excluded from this PoC.
- No upstream container image, Kubernetes manifests or multi-tenant model; one server process per user profile.
- Persistence of worktrees and pairing identity requires a PVC; this PoC deliberately uses ephemeral storage.

## Rationale

Coding agents are becoming a major AI workload. Orca's server mode offers a way
to run agent workspaces on shared infrastructure with separate working directories per task via Git
worktrees. Validating that the server runs unprivileged on OpenShift and that its
core workspace features work there tests the "agents as governable platform
workloads" part of the Agentic AI strategy. It does not enrich model inference or
customization directly, and its integration with OpenShift AI would be through
agent CLIs pointed at OpenShift AI model endpoints, which is outside this PoC.
