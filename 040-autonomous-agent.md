# Use Case: An Autonomous Agent Acting on Its Own Behalf

Run an agent on a schedule, with no person involved, and have its tool calls arrive with the agent's own identity.

On-behalf-of (OBO) needs a user. A scheduled run has none: nobody is signed in when it fires. So an autonomous agent does not use OBO. It authenticates as itself, with a token that Agent Substrate issues for the agent, and the destination trusts that issuer instead of the token exchange service.

| | On-behalf-of (labs 010 to 014) | Autonomous (this lab) |
|---|---|---|
| Who starts the work | A signed-in user | A schedule |
| Setting on the MCP server | `onBehalfOf: {}` | `actorJwt` |
| Token issuer the destination trusts | The STS | Agent Substrate |
| Subject of the token | The user | The agent |

## Lab Objectives

- Put `whoami` behind a gateway that accepts only tokens issued to agents
- Create an MCP server reference with `actorJwt`, and an agent that uses it
- Create a schedule for that agent in the UI, and run it
- Read what the destination received: an agent, and no user
- Run an OBO agent on a schedule too, and see that it has nobody to act for

## Prerequisites

- The baseline from [001](001-kind-cluster.md) to [004](004-enterprise-agentgateway-sts.md)
- The `obo-mcp` agent from [010](010-mcp-server-obo.md), for step 7
- The UI, signed in as `alice`: [012 steps 1 and 2](012-ui-walkthrough.md#1-forward-the-ui)

## What Gets Installed

| Object | Namespace | Purpose |
|---|---|---|
| Gateway `agent-gateway`, HTTPRoute `agent-whoami` | `obo-demo` | A destination for agents acting as themselves |
| EnterpriseAgentgatewayPolicy `require-agent-token` | `obo-demo` | Accepts only tokens that Agent Substrate issued to an agent |
| RemoteMCPServer `whoami-as-agent` | `kagent` | `whoami`, called with the agent's own identity |
| AgentTemplate and Agent `nightly-check` | `kagent` | The autonomous agent |
| Schedules `nightly-check` and `obo-on-a-schedule` | kagent, created in the UI | The runs |

## 1. Deploy a Gateway for Agents

```bash
kubectl apply -f - <<'EOF'
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata:
  name: agent-gateway
  namespace: obo-demo
spec:
  gatewayClassName: enterprise-agentgateway
  listeners:
  - name: http
    port: 8080
    protocol: HTTP
    allowedRoutes:
      namespaces:
        from: Same
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: agent-whoami
  namespace: obo-demo
spec:
  parentRefs:
  - name: agent-gateway
  rules:
  - matches:
    - path:
        type: PathPrefix
        value: /mcp
    backendRefs:
    - name: whoami
      port: 3001
---
apiVersion: enterpriseagentgateway.solo.io/v1alpha1
kind: EnterpriseAgentgatewayPolicy
metadata:
  name: require-agent-token
  namespace: obo-demo
spec:
  targetRefs:
  - group: gateway.networking.k8s.io
    kind: Gateway
    name: agent-gateway
  traffic:
    jwtAuthentication:
      mode: Strict
      preserveToken: true
      providers:
      - issuer: https://idp.ate-system.svc
        audiences:
        - http://agent-gateway.obo-demo.svc.cluster.local:8080
        jwks:
          remote:
            url: https://idp.ate-system.svc/openid/v1/jwks
  frontend:
    accessLog:
      attributes:
        add:
        - name: jwt.iss
          expression: jwt.iss
        - name: jwt.sub
          expression: jwt.sub
        - name: jwt.atespace
          expression: 'jwt["actor.ate.dev"].atespace'
EOF

kubectl wait gateway/agent-gateway -n obo-demo --for=condition=Programmed --timeout=180s
kubectl rollout status deploy/agent-gateway -n obo-demo --timeout=180s
kubectl get enterpriseagentgatewaypolicy require-agent-token -n obo-demo
```

Expected: the policy shows `ACCEPTED` `True` and `ATTACHED` `True`.

This policy has the same shape as `require-obo-token` in [004](004-enterprise-agentgateway-sts.md#7-deploy-the-destination-gateway). Only the issuer differs:

| | `obo-gateway` | `agent-gateway` |
|---|---|---|
| `issuer` | The STS | `https://idp.ate-system.svc`, Agent Substrate's issuer |
| Accepts | A user's token, exchanged | An agent's own token |

The keys are fetched over HTTPS. That works because [004](004-enterprise-agentgateway-sts.md#3-write-the-agentgateway-values) mounted the CA bundle for that host into the agentgateway controller.

## 2. Create the MCP Server Reference

```bash
kubectl apply -f - <<'EOF'
apiVersion: api.kagent.dev/v1alpha3
kind: RemoteMCPServer
metadata:
  name: whoami-as-agent
  namespace: kagent
spec:
  description: whoami, called with the agent's own identity.
  url: http://agent-gateway.obo-demo.svc.cluster.local:8080/mcp
  actorJwt:
    audiences: [http://agent-gateway.obo-demo.svc.cluster.local:8080]
EOF

kubectl get remotemcpserver whoami-as-agent -n kagent
```

- **`actorJwt`** selects the agent's own identity as the credential. It is on the open source `RemoteMCPServer` kind. No enterprise kind is needed.
- **`audiences`** is what the token is valid for. Unlike OBO, you set it yourself. It must match the `audiences` in the gateway's policy.

`actorJwt`, `tokenPassthrough`, and `onBehalfOf` are mutually exclusive on one server.

## 3. Create the Agent

```bash
kubectl apply -f - <<'EOF'
apiVersion: api.kagent.dev/v1alpha3
kind: AgentTemplate
metadata:
  name: nightly-check
  namespace: kagent
spec:
  description: Runs unattended on a schedule and reports the identity it called with.
  systemPrompt: |
    You run unattended, on a schedule. Nobody reads your answer live.
    Call the whoami tool. Then answer with these five lines and nothing else.
    Write "none" for a value the tool returns as null:
    Caller: <caller>
    User: <user>
    Agent: <acting_agent>
    Token issuer: <token_issuer>
    Token audience: <token_audience>
  modelConfig:
    name: default-model-config
  tools:
  - mcp:
      server:
        kind: RemoteMCPServer
        name: whoami-as-agent
      tools: [whoami]
---
apiVersion: api.kagent.dev/v1alpha3
kind: Agent
metadata:
  name: nightly-check
  namespace: kagent
spec:
  template:
    ref:
      name: nightly-check
  harnessRef:
    name: kagent-default
EOF

kubectl wait agent/nightly-check -n kagent --for=condition=Ready --timeout=300s
```

## 4. Create a Schedule

In the UI, signed in as `alice`:

1. Open **Schedules**, then select **New schedule**.
2. **Schedule name**: `nightly-check`
3. **Agent**: `kagent/nightly-check`
4. **Repeat**: leave `Daily`. **At time**: leave the default.
5. **Prompt**: `Run the nightly check.`
6. Leave **Execution timeout** at `900`, and select **Create**.

![New schedule form for the nightly-check agent](assets/images/ui-schedule-new.png)

The schedule's page opens. It shows the agent, the next execution, and an empty **Execution history**.

A schedule belongs to the person who created it. That person is not signed in when it runs.

## 5. Run It Now

Do not wait for the clock. On the schedule's page, select **Run**.

After a few seconds, select the refresh button next to **Run**. **Execution history** shows one row:

| Trigger | State |
|---|---|
| `Manual` | `Succeeded` |

![Schedule page with one succeeded execution](assets/images/ui-schedule-ran.png)

Select **Open conversation** on that row. Each execution starts a new conversation, and this is the one. Expected, with your own ID:

```
Caller: an agent, on its own behalf
User: none
Agent: actor/kagent/session-01a29915-9135-7f04-a434-50a982288b27
Token issuer: https://idp.ate-system.svc
Token audience: http://agent-gateway.obo-demo.svc.cluster.local:8080
```

There is no user in that answer. The run was started by a schedule, and the destination saw the agent and nothing else.

## 6. Read What the Gateway Saw

```bash
kubectl logs -n obo-demo deploy/agent-gateway --since=10m \
  | grep 'request' \
  | grep -oE 'http\.status=[0-9]+|jwt\.(iss|sub|atespace)="[^"]*"' | paste - - - - | sort -u
```

Expected:

```
http.status=200	jwt.iss="https://idp.ate-system.svc"	jwt.sub="actor/kagent/session-01a29915-9135-7f04-a434-50a982288b27"	jwt.atespace="kagent"
```

| Field | Meaning |
|---|---|
| `jwt.iss` | Agent Substrate issued the token |
| `jwt.sub` | The agent's own identity for this run |
| `jwt.atespace` | The space the agent runs in. It is `kagent` in this install. |

Compare with a line from `obo-gateway` in [011](011-cli-walkthrough.md#5-follow-the-request): there, `jwt.sub` was a person and the agent was in `jwt.act`. Here the agent is the subject, and there is no `act`.

## 7. Run an On-Behalf-Of Agent on a Schedule

Now see why an autonomous agent cannot use OBO. Create a second schedule, the same way as step 4:

- **Schedule name**: `obo-on-a-schedule`
- **Agent**: `kagent/obo-mcp`
- **Prompt**: `Who am I, and which agent is acting for me?`

Select **Create**, then **Run**. Refresh, then select **Open conversation**.

The execution's state is `Succeeded`, because the agent ran and answered. But the answer has no user in it. In the validated run it was:

```
User: unavailable (unavailable)
Acting agent: obo_mcp
Token issuer: unavailable
Token audience: unavailable
```

The agent could not call `whoami`. Check the destination: it received nothing from this run.

```bash
kubectl logs -n obo-demo deploy/obo-gateway --since=3m | grep -c 'route=obo-demo/whoami '
```

Expected: `0`, if nobody else used `obo-mcp` in the last three minutes.

`obo-mcp` calls its MCP server on behalf of a user. This run had no user, so there was no token to exchange, and the call was never made. Nothing fell back to a weaker credential.

## What You Saw

| | The autonomous agent | The OBO agent, on a schedule |
|---|---|---|
| Credential | `actorJwt` | `onBehalfOf` |
| Reached its destination | Yes | No |
| Destination saw a user | No | Not applicable |
| Destination saw the agent | Yes, as the subject | Not applicable |

Choose by who the work is for. Work that a person asks for uses OBO, so that the destination can authorize that person. Work that nobody asks for uses the agent's own identity, and the destination authorizes the agent.

## What to Keep in Mind

- **The agent's token names the run, not the Agent object.** `jwt.sub` is `actor/<space>/session-<id>`, with a new ID for each run. The token carried no agent name in the validated run. A destination can tell that an agent from a given space is calling. To tell two agents in one space apart, give each its own `audiences` value and its own route or gateway.
- **An autonomous agent's access is the agent's.** No person's permissions limit it. Give its destination a rule that fits what the agent should do, and nothing more.
- **`Succeeded` means the run finished.** It does not mean every tool call worked. Read the conversation, as in step 7.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `require-agent-token` is not `ACCEPTED` | A field is wrong | `kubectl get enterpriseagentgatewaypolicy require-agent-token -n obo-demo -o yaml` and read `status.ancestors[].conditions` |
| The run's answer says the `whoami` tool is not available | The gateway refused the token | `kubectl logs -n obo-demo deploy/agent-gateway --since=5m \| grep -o 'error="[^"]*"'`. The `audiences` in step 1 and step 2 must be equal. |
| The gateway logs `token uses the unknown key` | The gateway could not load the issuer's keys | Check that [004 step 3](004-enterprise-agentgateway-sts.md#3-write-the-agentgateway-values) has the `controller.extra*` values, then `kubectl rollout restart deploy/enterprise-agentgateway -n agentgateway-system` |
| The agent is missing from the **Agent** list in the schedule form | The Agent is not `Ready` | `kubectl get agent nightly-check -n kagent` |
| The execution stays in a running state | The first run of a new agent starts slowly | Wait a minute, then refresh |

## Cleanup

Delete the two schedules in the UI first. Open each one from **Schedules**, select **Delete schedule** at the bottom of its page, then **Delete** to confirm.

Then remove this lab's objects:

```bash
kubectl delete agent nightly-check -n kagent --ignore-not-found
kubectl delete agenttemplate nightly-check -n kagent --ignore-not-found
kubectl delete remotemcpserver whoami-as-agent -n kagent --ignore-not-found
kubectl delete enterpriseagentgatewaypolicy require-agent-token -n obo-demo --ignore-not-found
kubectl delete httproute agent-whoami -n obo-demo --ignore-not-found
kubectl delete gateway agent-gateway -n obo-demo --ignore-not-found
```

## Next

- [041 - Use Case: An Agent Working with a Colleague](041-working-with-a-colleague.md)
- [042 - Use Case: An Agent Talking to a Customer](042-customer-facing-agent.md)
