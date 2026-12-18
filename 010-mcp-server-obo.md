# MCP Server On-Behalf-Of

Create an agent whose MCP tool calls reach the server as the signed-in user, with the agent named as the actor.

One field does it. `EnterpriseRemoteMCPServer` is kagent's `RemoteMCPServer` plus `spec.onBehalfOf`. When an agent uses a tool from it, calls to that server carry an exchanged token.

This lab creates the objects. [011](011-cli-walkthrough.md) and [012](012-ui-walkthrough.md) then call the agent, from the CLI and from the UI.

## Lab Objectives

- Create an `EnterpriseRemoteMCPServer` with `onBehalfOf` that points at `whoami` behind `obo-gateway`
- Create an `AgentTemplate` and an `Agent` that use its `whoami` tool
- Read the Agent's conditions to confirm kagent accepted the OBO binding

## Prerequisites

- The baseline from [001](001-kind-cluster.md) to [004](004-enterprise-agentgateway-sts.md)

## What Gets Installed

| Object | Namespace | Purpose |
|---|---|---|
| EnterpriseRemoteMCPServer `whoami-obo` | `kagent` | The `whoami` MCP server, called with an OBO token |
| AgentTemplate and Agent `obo-mcp` | `kagent` | An agent with the `whoami` tool, on the built-in `kagent-default` Harness |

## 1. Create the MCP Server Reference

```bash
kubectl apply -f - <<'EOF'
apiVersion: kagent-enterprise.solo.io/v1alpha1
kind: EnterpriseRemoteMCPServer
metadata:
  name: whoami-obo
  namespace: kagent
spec:
  description: whoami MCP server behind the OBO gateway. Called with an exchanged token.
  url: http://obo-gateway.obo-demo.svc.cluster.local:8080/mcp
  onBehalfOf: {}
EOF

kubectl get enterpriseremotemcpserver -n kagent
```

What each field does:

- **`url`** is the MCP endpoint. Its origin, `http://obo-gateway.obo-demo.svc.cluster.local:8080`, becomes the audience of the OBO token. That is why the policy in [004](004-enterprise-agentgateway-sts.md#7-deploy-the-destination-gateway) accepts exactly that audience.
- **`onBehalfOf: {}`** has no settings. Which exchange to use comes from the install, `enterprise.onBehalfOf.tokenExchangeName`.

Rules the CRD enforces:

- `onBehalfOf`, `actorJwt`, and `tokenPassthrough` are mutually exclusive. `tokenPassthrough: false` still counts as set, so leave unused fields out.
- `headersFrom` cannot set `Authorization` when `onBehalfOf` is set.

> **Plain HTTP is accepted with `onBehalfOf`.** The destination receives the exchanged token, not the caller's own. With `tokenPassthrough`, which sends the caller's own token, kagent requires HTTPS.

> **The `ACCEPTED` column stays empty.** The server's tools are discovered during a conversation, when a user is present.

## 2. Create the Agent

```bash
kubectl apply -f - <<'EOF'
apiVersion: api.kagent.dev/v1alpha3
kind: AgentTemplate
metadata:
  name: obo-mcp
  namespace: kagent
spec:
  description: Calls the whoami MCP server on behalf of the signed-in user.
  systemPrompt: |
    You are a helpful assistant. When asked who the user is, or who you are acting for,
    call the whoami tool. Then answer with these four lines and nothing else:
    User: <user> (<user_subject>)
    Acting agent: <acting_agent>
    Token issuer: <token_issuer>
    Token audience: <token_audience>
  modelConfig:
    name: default-model-config
  tools:
  - mcp:
      server:
        group: kagent-enterprise.solo.io
        kind: EnterpriseRemoteMCPServer
        name: whoami-obo
      tools: [whoami]
---
apiVersion: api.kagent.dev/v1alpha3
kind: Agent
metadata:
  name: obo-mcp
  namespace: kagent
spec:
  template:
    ref:
      name: obo-mcp
  harnessRef:
    name: kagent-default
EOF

kubectl wait agent/obo-mcp -n kagent --for=condition=Ready --timeout=300s
```

- **`server.group` and `server.kind`** select the enterprise kind. Without `group`, the reference means a `RemoteMCPServer` in `api.kagent.dev`.
- **`modelConfig`** is the install's default model. It calls OpenAI with the API key, not with OBO. [020](020-model-obo.md) changes that.
- **`harnessRef`** is the `kagent-default` Harness that the install created.

## 3. Read the Agent's Conditions

```bash
kubectl get agent obo-mcp -n kagent -o json \
  | jq -r '.status.conditions[] | "\(.type)=\(.status)  \(.message)"'
```

Expected:

```
Accepted=True  Agent explicitly selects its template and harness
EgressPoliciesApplied=True  All requested egress grants are admitted
ResolvedRefs=True  All runtime references resolved
Compatible=True  Resolved configuration is compatible with the Harness
Ready=True  ActorTemplate golden snapshot is ready
```

- `ResolvedRefs` means kagent found the `EnterpriseRemoteMCPServer`.
- `Compatible` means the Harness can use OBO. The same template on the `claude-default` Harness reports `Compatible=False`, reason `UnsupportedConfiguration`, message `Claude does not support EnterpriseRemoteMCPServer "whoami-obo" onBehalfOf`, and `Ready=False`.

## Run It

Pick one, or do both:

- [011 - CLI Walkthrough](011-cli-walkthrough.md)
- [012 - UI Walkthrough](012-ui-walkthrough.md)

## Troubleshooting

These cover any OBO call in the workshop. Start with the log of Substrate's egress gateway:

```bash
kubectl logs -n ate-system deploy/atenet-egress --since=10m \
  | grep 'http.host=obo-gateway' | grep -o 'http.status=[0-9]*.*error="[^"]*"'
```

| Symptom | Cause | Fix |
|---|---|---|
| The agent answers that the `whoami` tool is not available | The call to the MCP server was refused | Read the egress gateway log with the command above |
| Egress log: `http.status=403` and `error="token exchange denied: invalid_grant"` | The STS refused the user token or the actor token. In the validated run this happened after Keycloak restarted and got new signing keys. | `kubectl rollout restart deploy/enterprise-agentgateway -n agentgateway-system`, sign in again, and start a new conversation |
| Egress log: `http.status=403`, and the STS log has no `/oauth2/token` line | The exchange name is wrong, or the user's token expired | Check `enterprise.onBehalfOf.tokenExchangeName` against `entTokenExchanges[].name` in [003](003-install-kagent-substrate.md). For an expired token, sign in again and send a new message. |
| `obo-gateway` log: `http.status=401` | The OBO token's audience or issuer does not match the policy | The `audiences` value in [004 step 7](004-enterprise-agentgateway-sts.md#7-deploy-the-destination-gateway) must equal the origin of `spec.url` |
| Agent condition `Compatible=False`, reason `UnsupportedConfiguration` | The Harness is `claude` or `codex` | Use a `kagent` Harness, such as `kagent-default` |
| Agent condition `ResolvedRefs=False` | The tool binding has no `group`, or the name is wrong | Set `group: kagent-enterprise.solo.io` and `kind: EnterpriseRemoteMCPServer` |
| New conversations fail to start, with a message about `enterprise.onBehalfOf.tokenExchangeName` | The install names no exchange | Set it in `kagent-values.yaml` and run the install again |

The STS logs one line per exchange:

```bash
kubectl logs -n agentgateway-system deploy/enterprise-agentgateway --since=10m | grep '/oauth2/token'
```

`"status_code":200` is a successful exchange. `400` is a refused one.

## Cleanup

Removes only this lab's objects. Skip it if you are continuing to [011](011-cli-walkthrough.md) or [012](012-ui-walkthrough.md).

```bash
kubectl delete agent obo-mcp -n kagent --ignore-not-found
kubectl delete agenttemplate obo-mcp -n kagent --ignore-not-found
kubectl delete enterpriseremotemcpserver whoami-obo -n kagent --ignore-not-found
```

## Next

- [011 - CLI Walkthrough](011-cli-walkthrough.md)
- [012 - UI Walkthrough](012-ui-walkthrough.md)
- [020 - Model On-Behalf-Of](020-model-obo.md)
