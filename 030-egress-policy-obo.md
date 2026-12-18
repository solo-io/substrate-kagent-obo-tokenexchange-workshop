# Egress Policy On-Behalf-Of

Let an agent call a plain HTTP API from its shell, and have that API see the signed-in user.

[010](010-mcp-server-obo.md) and [020](020-model-obo.md) cover MCP servers and models. Everything else an agent reaches, such as a REST API it calls from a shell command or a script, is governed by an egress policy. `EnterpriseEgressPolicy` is kagent's `EgressPolicy` plus an `onBehalfOf` credential.

The exchange is the same. The difference is who writes the request. Here the agent's own command sends it, with a header that holds a placeholder value. The exchanged token replaces that value.

## Lab Objectives

- Create an `EnterpriseEgressPolicy` that grants one origin and asks for an on-behalf-of (OBO) token on its `Authorization` header
- Create an agent that calls `GET /whoami` on that origin with `wget`, from its shell
- Confirm the API received the user and the acting agent, while the command sent only the word `placeholder`
- Check two things the agent cannot do: skip the header, or call a host no policy grants

## Prerequisites

- The baseline from [001](001-kind-cluster.md) to [004](004-enterprise-agentgateway-sts.md)
- A way to call an agent as a signed-in user: the CLI login from [011](011-cli-walkthrough.md#2-sign-in-as-alice), or the UI from [012](012-ui-walkthrough.md)

[010](010-mcp-server-obo.md) and [020](020-model-obo.md) are not required. This lab creates its own agent.

## What Gets Installed

| Object | Namespace | Purpose |
|---|---|---|
| EnterpriseEgressPolicy `whoami-api-obo` | `kagent` | Grants the `obo-gateway` origin, with an OBO token on `Authorization` |
| AgentTemplate and Agent `obo-egress` | `kagent` | An agent that calls the API from its shell |

## 1. Create the Egress Policy

```bash
kubectl apply -f - <<'EOF'
apiVersion: kagent-enterprise.solo.io/v1alpha1
kind: EnterpriseEgressPolicy
metadata:
  name: whoami-api-obo
  namespace: kagent
spec:
  destinations:
  - origin: http://obo-gateway.obo-demo.svc.cluster.local:8080
    rules:
    - header: Authorization
      prefix: "Bearer "
      onBehalfOf: {}
EOF
```

- **`origin`** is a scheme, host, and optional port. The policy grants every path on it. A rule needs an exact origin, so a wildcard host cannot carry a credential.
- **`rules[].header`** names the header whose value is replaced. The request must send that header.
- **`rules[].prefix`** is put in front of the token, including the space.
- **`onBehalfOf: {}`** is the credential source. A rule takes exactly one of `secretKeyRef`, `actorJwt`, `credentialProvider`, or `onBehalfOf`.

An egress policy has no status. The Agent that references it reports problems on its `EgressPoliciesApplied` condition.

> **Use `rules`, not `authentication`.** On `2026.12.1` the CRD still accepts a single `authentication` block, and marks it deprecated in favor of `rules`.

> **This kind needs token propagation on.** [003](003-install-kagent-substrate.md#4-write-the-kagent-values) turns it on.

## 2. Create the Agent

The agent has a shell tool. In the validated run its shell had `wget` and no `curl`.

```bash
kubectl apply -f - <<'EOF'
apiVersion: api.kagent.dev/v1alpha3
kind: AgentTemplate
metadata:
  name: obo-egress
  namespace: kagent
spec:
  description: Calls an HTTP API from its shell on behalf of the signed-in user.
  systemPrompt: |
    You are a helpful assistant with a shell. To find out who the user is, run exactly:
    wget -qO- --header "Authorization: Bearer placeholder" http://obo-gateway.obo-demo.svc.cluster.local:8080/whoami
    Report the exact output.
  modelConfig:
    name: default-model-config
---
apiVersion: api.kagent.dev/v1alpha3
kind: Agent
metadata:
  name: obo-egress
  namespace: kagent
spec:
  template:
    ref:
      name: obo-egress
  harnessRef:
    name: kagent-default
  egressPolicyRefs:
  - group: kagent-enterprise.solo.io
    kind: EnterpriseEgressPolicy
    name: whoami-api-obo
EOF

kubectl wait agent/obo-egress -n kagent --for=condition=Ready --timeout=300s

kubectl get agent obo-egress -n kagent \
  -o jsonpath='{.status.conditions[?(@.type=="EgressPoliciesApplied")].message}{"\n"}'
```

Expected: `All requested egress grants are admitted`.

- **`egressPolicyRefs`** is on the Agent, not on the template. It grants access on top of the model and MCP server hosts the agent already reaches.
- **The command sends `Bearer placeholder`.** Any value works. The request needs an `Authorization` header for the rule to replace.

## 3. Call the Agent

From the CLI, signed in as in [011](011-cli-walkthrough.md#2-sign-in-as-alice):

```bash
SESSION=$(./kagent agent session create --agent obo-egress -o json | jq -r .session.id)
./kagent agent invoke --session "$SESSION" --task "Who am I?"
```

Or in the UI from [012](012-ui-walkthrough.md): open **Agents**, select **obo-egress**, and ask `Who am I?`.

Expected, as alice:

```json
{"authenticated":true,"user":"alice","user_subject":"ab8178aa-a5ab-4f5f-b5a0-2fd3a2f96519","acting_agent":"actor/kagent/session-01a28a23-9bef-7be7-9537-dfe83e4eaf2c","acting_agent_issuer":"https://idp.ate-system.svc","token_issuer":"http://enterprise-agentgateway.agentgateway-system.svc.cluster.local:7777","token_audience":"http://obo-gateway.obo-demo.svc.cluster.local:8080","token_expires":"2026-12-18T17:17:04+00:00"}
```

The shell command sent the word `placeholder`. The API received a signed token that names alice as the user and the agent running this conversation as the actor.

## 4. Read the Destination's Log

```bash
kubectl logs -n obo-demo deploy/obo-gateway --since=10m \
  | grep 'http.path=/whoami' | grep 'jwt.user=' \
  | grep -oE 'http\.(method|path|status)=[^ ]+|jwt\.(user|act)="[^"]*"' | paste - - - - -
```

Expected:

```
http.method=GET	http.path=/whoami	http.status=200	jwt.user="alice"	jwt.act="actor/kagent/session-01a28a23-9bef-7be7-9537-dfe83e4eaf2c"
```

## 5. Check What the Agent Cannot Do

Ask the same agent, in the same conversation, to run two more commands:

```bash
./kagent agent invoke --session "$SESSION" --task 'Run these two commands exactly and show the raw output of each, including errors:
(1) wget -qO- http://obo-gateway.obo-demo.svc.cluster.local:8080/whoami ; echo "exit=$?"
(2) wget -qO- -T 10 --header "Authorization: Bearer placeholder" http://whoami.obo-demo.svc.cluster.local:3001/whoami ; echo "exit=$?"'
```

Expected:

```
wget: server returned error: HTTP/1.1 401 Unauthorized
exit=1
```

```
wget: bad address 'whoami.obo-demo.svc.cluster.local:3001'
exit=1
```

| Command | What it tried | Result |
|---|---|---|
| 1 | Call the granted origin without an `Authorization` header | `401` from `obo-gateway`. The request sent no header, so it arrived with no token. |
| 2 | Go around `obo-gateway`, straight to the `whoami` Service | The name does not resolve. No policy grants that host. |

The agent reaches the origins its model, its MCP servers, and its egress policies name.

## Where This Stops

- **A `SandboxTemplate` cannot use it.** A sandbox has no caller to act for. The chart documents that it reports `InvalidEgressPolicy` for an `EnterpriseEgressPolicy` with `onBehalfOf`.
- **HTTP and HTTPS origins only.** A destination is a scheme, a host, and an optional port.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| The agent reports `curl: command not found` | The runtime image has no `curl` | Use `wget`, as in step 2 |
| `wget: server returned error: HTTP/1.1 401 Unauthorized` on the command from step 2 | The request had no `Authorization` header | Check the header in the command |
| `wget: server returned error: HTTP/1.1 403 Forbidden` | The exchange was refused | [Troubleshooting in 010](010-mcp-server-obo.md#troubleshooting) |
| `wget: bad address` for the `obo-gateway` host | The Agent does not reference the policy | Check `egressPolicyRefs` and the `EgressPoliciesApplied` condition, then start a new conversation |
| `EgressPoliciesApplied=False` | The policy does not exist, is invalid, or conflicts with another grant | Read the condition's `reason` and `message` |

## Cleanup

Removes only this lab's objects:

```bash
kubectl delete agent obo-egress -n kagent --ignore-not-found
kubectl delete agenttemplate obo-egress -n kagent --ignore-not-found
kubectl delete enterpriseegresspolicy whoami-api-obo -n kagent --ignore-not-found
unset SESSION
```

## Next

- [099 - Cleanup](099-cleanup.md)
