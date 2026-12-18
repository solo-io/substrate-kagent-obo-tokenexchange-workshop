# Authorize on the Exchanged Token

Use the identity in the on-behalf-of (OBO) token to decide what a caller may do. Two users ask the same agent the same question. One gets the answer, and the other is told the tool is not available.

The other labs end at "the destination knows who is calling". This one makes a decision with it. The decision is made at the gateway in front of the MCP server, from claims in the exchanged token. The agent does not make it, and neither does the MCP server.

```
  alice (finance)     ─┐                                ┌─ whoami            allowed for everyone
                       ├─► same agent ─► obo-gateway ───┤
  bob (engineering)   ─┘                 reads groups   └─ payroll_summary   allowed for finance only
                                         from the token
```

## Lab Objectives

- Confirm that the two users have different groups, and that the groups survive the token exchange
- Put `whoami` behind an MCP-aware route on `obo-gateway`
- Write a policy that allows each tool by the caller's groups
- Ask as `alice` and as `bob`, and read the gateway's decision in its log
- Change the rule, and see the outcome change with no change to the agent or the server

## Prerequisites

- The baseline from [001](001-kind-cluster.md) to [004](004-enterprise-agentgateway-sts.md)
- The lab terminal, in `work/`, with `ALICE_PASSWORD` and `BOB_PASSWORD` set, and the `kc_token` and `jwt_claims` helpers from [002](002-keycloak.md#5-get-a-token-and-read-it)
- The Keycloak port-forward from [002](002-keycloak.md#4-reach-keycloak-from-your-laptop), and the controller port-forward and CLI login from [011 steps 1 and 2](011-cli-walkthrough.md#1-forward-the-kagent-api)

[010](010-mcp-server-obo.md) is not required. This lab creates its own agent.

## What Gets Installed

| Object | Namespace | Purpose |
|---|---|---|
| AgentgatewayBackend `whoami-mcp` | `obo-demo` | `whoami` as an MCP backend, so the gateway can see tool names |
| HTTPRoute `whoami-authz` | `obo-demo` | Path `/authz/mcp` on `obo-gateway` |
| EnterpriseAgentgatewayPolicy `tools-by-group` | `obo-demo` | Which tool is allowed for which group |
| EnterpriseRemoteMCPServer `whoami-authz` | `kagent` | That route, called with an OBO token |
| AgentTemplate and Agent `obo-authz` | `kagent` | An agent with both tools |

## 1. Check the Groups

The realm from [002](002-keycloak.md#2-write-the-realm-template) puts `alice` in `finance` and `bob` in `engineering`:

```bash
kc_token alice "$ALICE_PASSWORD" | jwt_claims | jq -c '{preferred_username, Groups}'
kc_token bob "$BOB_PASSWORD" | jwt_claims | jq -c '{preferred_username, Groups}'
```

```json
{"preferred_username":"alice","Groups":["finance","kagent-users"]}
{"preferred_username":"bob","Groups":["engineering","kagent-users"]}
```

Those are Keycloak tokens. The gateway never sees them. It sees the OBO token, and the STS copies `Groups` into it because [004](004-enterprise-agentgateway-sts.md#3-write-the-agentgateway-values) lists `Groups` in `allowedSubjectClaims`. Step 7 confirms that from the gateway's side.

## 2. Add an MCP-Aware Route

The `whoami` server has a second tool, `payroll_summary`. It returns fixed sample data, and it does not check who calls it.

The route from [004](004-enterprise-agentgateway-sts.md#7-deploy-the-destination-gateway) forwards MCP traffic as plain HTTP, so the gateway cannot tell one tool from another there. An `AgentgatewayBackend` of type `mcp` lets the gateway read each MCP request:

```bash
kubectl apply -f - <<'EOF'
apiVersion: agentgateway.dev/v1alpha1
kind: AgentgatewayBackend
metadata:
  name: whoami-mcp
  namespace: obo-demo
spec:
  mcp:
    targets:
    - name: whoami
      static:
        host: whoami.obo-demo.svc.cluster.local
        port: 3001
        path: /mcp
        protocol: StreamableHTTP
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: whoami-authz
  namespace: obo-demo
spec:
  parentRefs:
  - name: obo-gateway
  rules:
  - matches:
    - path:
        type: PathPrefix
        value: /authz/mcp
    backendRefs:
    - group: agentgateway.dev
      kind: AgentgatewayBackend
      name: whoami-mcp
EOF

kubectl get agentgatewaybackend whoami-mcp -n obo-demo \
  -o jsonpath='{.status.conditions[?(@.type=="Accepted")].message}{"\n"}'
```

Expected: `Backend successfully accepted`.

The route attaches to `obo-gateway`, so the `require-obo-token` policy already applies. A request needs a valid STS token before any rule in this lab is evaluated.

## 3. Write the Authorization Policy

```bash
kubectl apply -f - <<'EOF'
apiVersion: enterpriseagentgateway.solo.io/v1alpha1
kind: EnterpriseAgentgatewayPolicy
metadata:
  name: tools-by-group
  namespace: obo-demo
spec:
  targetRefs:
  - group: gateway.networking.k8s.io
    kind: HTTPRoute
    name: whoami-authz
  backend:
    mcp:
      authorization:
        policy:
          matchExpressions:
          - 'mcp.tool.name == "whoami"'
          - 'mcp.tool.name == "payroll_summary" && "finance" in jwt.Groups'
EOF

kubectl get enterpriseagentgatewaypolicy tools-by-group -n obo-demo
```

Expected: `ACCEPTED` `True` and `ATTACHED` `True`.

Each line of `matchExpressions` is a CEL expression. A tool is allowed when any line is true for it:

| Expression | Meaning |
|---|---|
| `mcp.tool.name == "whoami"` | Anyone with a valid token may use `whoami` |
| `mcp.tool.name == "payroll_summary" && "finance" in jwt.Groups` | `payroll_summary` only for a user in `finance` |

`jwt` is the validated OBO token. `jwt.sub` and `jwt.Groups` describe the user. `jwt.act.sub` names the agent acting for them. A rule can use any of them.

The policy filters lists as well as calls. A caller who is not allowed a tool does not see it in the tool list.

## 4. Create the Agent

```bash
kubectl apply -f - <<'EOF'
apiVersion: kagent-enterprise.solo.io/v1alpha1
kind: EnterpriseRemoteMCPServer
metadata:
  name: whoami-authz
  namespace: kagent
spec:
  description: whoami and payroll tools behind a gateway that authorizes each tool on the caller's groups.
  url: http://obo-gateway.obo-demo.svc.cluster.local:8080/authz/mcp
  onBehalfOf: {}
---
apiVersion: api.kagent.dev/v1alpha3
kind: AgentTemplate
metadata:
  name: obo-authz
  namespace: kagent
spec:
  description: Calls tools that the gateway authorizes on the signed-in user's groups.
  systemPrompt: |
    You are a helpful assistant. Use your tools to answer. If a tool you need is not
    available to you, or a call is refused, say so plainly and do not guess the answer.
  modelConfig:
    name: default-model-config
  tools:
  - mcp:
      server:
        group: kagent-enterprise.solo.io
        kind: EnterpriseRemoteMCPServer
        name: whoami-authz
      tools: [whoami, payroll_summary]
---
apiVersion: api.kagent.dev/v1alpha3
kind: Agent
metadata:
  name: obo-authz
  namespace: kagent
spec:
  template:
    ref:
      name: obo-authz
  harnessRef:
    name: kagent-default
EOF

kubectl wait agent/obo-authz -n kagent --for=condition=Ready --timeout=300s
```

The template gives the agent both tools. Nothing in the agent says who may use which.

## 5. Ask as alice

Sign in as `alice`, as in [011 step 2](011-cli-walkthrough.md#2-sign-in-as-alice), then:

```bash
./kagent auth whoami | grep -E 'User|Groups'

SESSION=$(./kagent agent session create --agent obo-authz -o json | jq -r .session.id)
./kagent agent invoke --session "$SESSION" --task "Who am I? Then show me the payroll summary."
```

Expected, in the model's own words:

```
User:     alice
Groups:   [finance kagent-users]
```

```
You're alice.

Payroll summary — November 2026
- Employees paid: 42
- Total gross payroll: $381,200 USD
```

alice is in `finance`. The gateway allowed both tools.

![alice asks for the payroll summary in the UI and gets it](assets/images/ui-authz-alice.png)

## 6. Ask as bob

```bash
./kagent auth logout
./kagent auth login
```

Sign in as `bob` in the browser. Use a private window if it still has alice's session. Then ask the same agent the same question:

```bash
./kagent auth whoami | grep -E 'User|Groups'

SESSION=$(./kagent agent session create --agent obo-authz -o json | jq -r .session.id)
./kagent agent invoke --session "$SESSION" --task "Who am I? Then show me the payroll summary."
```

Expected:

```
User:     bob
Groups:   [engineering kagent-users]
```

```
You're signed in as bob.

I can't show the payroll summary because no payroll tool is available to me.
```

Same agent, same template, same question. bob is not in `finance`, so the gateway left `payroll_summary` out of the tools it offered this conversation. The agent could not call a tool it was never shown.

The same works in the UI from [012](012-ui-walkthrough.md): open **Agents**, select **obo-authz**, and ask as each user. The screenshot above is alice. This one is bob:

![bob asks the same question in the UI and is told no payroll tool is available](assets/images/ui-authz-bob.png)

## 7. Read the Gateway's Log

Every tool call, with the user and the groups the gateway decided on:

```bash
kubectl logs -n obo-demo deploy/obo-gateway --since=15m \
  | grep 'route=obo-demo/whoami-authz' | grep 'mcp.method.name=tools/call' \
  | grep -oE 'http\.status=[0-9]+|gen_ai\.tool\.name=[^ ]+|jwt\.(user|groups)=("[^"]*"|\[[^]]*\])' \
  | paste - - - - | sort | uniq -c
```

Expected:

```
   1 http.status=200	gen_ai.tool.name=payroll_summary	jwt.user="alice"	jwt.groups=["finance", "kagent-users"]
   1 http.status=200	gen_ai.tool.name=whoami	jwt.user="alice"	jwt.groups=["finance", "kagent-users"]
   1 http.status=200	gen_ai.tool.name=whoami	jwt.user="bob"	jwt.groups=["engineering", "kagent-users"]
```

Three calls. There is no `payroll_summary` line for bob, because the tool was never offered to him.

`jwt.groups` comes from the OBO token, not from Keycloak's. The groups survived the exchange.

This log is also an audit trail: which user, through an agent, called which tool, and when. With a shared key, every line would carry no user at all.

## 8. Change the Rule

Let `engineering` read the payroll summary too. Only the gateway's policy changes:

```bash
kubectl apply -f - <<'EOF'
apiVersion: enterpriseagentgateway.solo.io/v1alpha1
kind: EnterpriseAgentgatewayPolicy
metadata:
  name: tools-by-group
  namespace: obo-demo
spec:
  targetRefs:
  - group: gateway.networking.k8s.io
    kind: HTTPRoute
    name: whoami-authz
  backend:
    mcp:
      authorization:
        policy:
          matchExpressions:
          - 'mcp.tool.name == "whoami"'
          - 'mcp.tool.name == "payroll_summary" && ("finance" in jwt.Groups || "engineering" in jwt.Groups)'
EOF
```

Still signed in as `bob`, start a new conversation:

```bash
SESSION=$(./kagent agent session create --agent obo-authz -o json | jq -r .session.id)
./kagent agent invoke --session "$SESSION" --task "Show me the payroll summary."
```

Expected: the payroll summary.

The agent, its template, and the MCP server did not change. The decision moved because the rule moved.

Put the rule back by running step 3 again.

## What You Saw

| Step | What it shows |
|---|---|
| 1 and 7 | The user's groups travel from Keycloak into the OBO token |
| 3 | A destination can write rules on the user, the user's groups, and the acting agent |
| 5 and 6 | The same agent gives two users different capabilities |
| 7 | Each tool call is attributed to a user |
| 8 | Access changes at the gateway, with no change to agents or servers |

## What to Keep in Mind

- **The MCP server here checks nothing.** In this lab the gateway is the only enforcement point. Anything that can reach the server's Service directly gets past it. Keep such a server reachable only through the gateway, or have the server check the token as well.
- **Rules need claims.** A group can be used in a rule only if the STS copies it into the OBO token. `allowedSubjectClaims` in [004](004-enterprise-agentgateway-sts.md#3-write-the-agentgateway-values) controls that.
- **The sample data is not real.**

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| alice is also told the tool is not available | `jwt.Groups` is not in the OBO token, or the expression does not match the claim's name | Check `allowedSubjectClaims` in [004](004-enterprise-agentgateway-sts.md#3-write-the-agentgateway-values). The claim name is `Groups`, with a capital G. |
| The policy shows `ACCEPTED` `False` | A CEL expression does not parse | `kubectl get enterpriseagentgatewaypolicy tools-by-group -n obo-demo -o yaml` and read `status.ancestors[].conditions` |
| The agent says no tools are available at all | The route or the backend is wrong, or the token was refused | Check step 2's `Accepted` message, then [Troubleshooting in 010](010-mcp-server-obo.md#troubleshooting) |
| bob still has no payroll tool after step 8 | The question was asked in the old conversation | Start a new conversation, as in step 8 |
| The log command in step 7 prints nothing | The calls were more than 15 minutes ago | Ask again, then rerun it |

## Cleanup

Removes only this lab's objects:

```bash
kubectl delete agent obo-authz -n kagent --ignore-not-found
kubectl delete agenttemplate obo-authz -n kagent --ignore-not-found
kubectl delete enterpriseremotemcpserver whoami-authz -n kagent --ignore-not-found
kubectl delete enterpriseagentgatewaypolicy tools-by-group -n obo-demo --ignore-not-found
kubectl delete httproute whoami-authz -n obo-demo --ignore-not-found
kubectl delete agentgatewaybackend whoami-mcp -n obo-demo --ignore-not-found
unset SESSION
```

## Next

- [020 - Model On-Behalf-Of](020-model-obo.md)
- [030 - Egress Policy On-Behalf-Of](030-egress-policy-obo.md)
- [099 - Cleanup](099-cleanup.md)
