# Orca on OpenShift

This PoC runs the Linux x64 server and CLI from release v1.4.316 in a single pod. It exercises Git worktrees, an Orca terminal and review state. Worktrees separate changes in a checkout. They share a Unix user and a Git repository, so this setup is for a single trusted operator.

## Deploy

Use a dedicated OpenShift project with permission to build images, deploy and execute commands in pods. Run from the repository root on the `autopoc` branch. Set `ORCA_NAMESPACE` to the existing project first. The build needs access to Red Hat UBI repositories and GitHub release assets.

```sh
export ORCA_NAMESPACE="${ORCA_NAMESPACE:?Set the target project first}"
oc -n "$ORCA_NAMESPACE" apply -f kubernetes/orca-server-build.yaml
oc -n "$ORCA_NAMESPACE" start-build orca-server --from-dir=autopoc/orca-server --follow --wait
oc -n "$ORCA_NAMESPACE" apply -f kubernetes/orca-server-deployment.yaml
oc -n "$ORCA_NAMESPACE" rollout status deployment/orca-server --timeout=300s
oc -n "$ORCA_NAMESPACE" exec deployment/orca-server -- orca-ide status --json
```

The ImageStream resolves the local tag at deployment. The server listens on loopback, with pairing disabled. The pod has no service account token, external Route or persistent storage. Replacing the pod loses all workspaces.

## Run the five checks

Use an environment with AutoPoC installed and the same OpenShift login. Keep the captured output private. The tests create a disposable repository in the pod, remove the task worktree and leave the fixture in temporary storage.

```sh
work=$(mktemp -d)
cp poc_test.py "$work/"
cp autopoc/orca-server/checks.yaml "$work/poc-state.yaml"
python -m autopoc.cli_tools capture-execution \
  --state "$work/poc-state.yaml" --script "$work/poc_test.py" \
  --service-url "http://127.0.0.1:6768"
```

The service URL describes the pod-local listener. All checks use `oc exec`. Expect five passing scenarios and exit code zero. This PoC does not exercise a model, a paid agent, desktop pairing or multi-user access.
