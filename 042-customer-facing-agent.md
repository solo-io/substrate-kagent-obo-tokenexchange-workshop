# Use Case: An Agent Talking to a Customer

An external customer signs in, chats with a support agent about their account, and gets their own data and nobody else's.

The other use cases are about people inside the company. This one is about someone outside it. Three things have to hold:

- **The customer is who the token says.** The agent's tool calls carry the customer's identity, through on-behalf-of (OBO).
- **A customer sees only their own account.** The account is chosen from the token, not from what the customer types.
- **A customer can reach the support agent and nothing else.** Not the employees' agents, and not the admin functions.

```
  carol (customer) ── chat ──► kagent ──► customer-support agent ──► obo-gateway ──► account_summary
  signs in with                 RBAC: customers may                  rule: customers     returns the
  client customer-portal        use this agent only                  only                caller's account
```

The "chat" in this lab is a small terminal helper that sends messages to the agent's API with the customer's token. A real customer portal would do the same from its backend.

## Lab Objectives

- Get tokens for two customers, from a client that is separate from the employees' clients
- Create a support agent whose one tool returns the signed-in customer's own account
- Add a gateway rule that admits customers only
- Add RBAC so that customers can use the support agent and nothing else
- Chat as `carol` and as `dave`, and try to cross from one account to the other

## Prerequisites

- The baseline from [001](001-kind-cluster.md) to [004](004-enterprise-agentgateway-sts.md)
- The lab terminal, in `work/`, with `CAROL_PASSWORD`, `DAVE_PASSWORD`, and `ALICE_PASSWORD` set, and the `kc_token` and `jwt_claims` helpers from [002](002-keycloak.md#5-get-a-token-and-read-it)
- The Keycloak port-forward from [002 step 4](002-keycloak.md#4-reach-keycloak-from-your-laptop), and the controller port-forward from [011 step 1](011-cli-walkthrough.md#1-forward-the-kagent-api)
- `uuidgen`

No other lab is required. This lab creates its own agent.

## What Gets Installed

| Object | Namespace | Purpose |
|---|---|---|
| AgentgatewayBackend `accounts-mcp`, HTTPRoute `customer-accounts` | `obo-demo` | The account tool, on path `/customers/mcp` of `obo-gateway` |
| EnterpriseAgentgatewayPolicy `customers-own-account` | `obo-demo` | Admits customers only |
| EnterpriseRemoteMCPServer `customer-accounts` | `kagent` | That route, called with an OBO token |
| AgentTemplate and Agent `customer-support` | `kagent` | The support agent |
| EnterpriseKagentRBACPolicy `employees`, `customers` | `kagent` | Who may use what in kagent |

## 1. Get a Customer Token

The realm from [002](002-keycloak.md#2-write-the-realm-template) has two customers, `carol` and `dave`, in the group `customers`. They sign in through the client `customer-portal`, not through the employees' `kagent-ui` or `kagent-cli`.

```bash
customer_token() {
  curl -fsS http://127.0.0.1:8180/realms/kagent/protocol/openid-connect/token \
    -d grant_type=password -d client_id=customer-portal -d scope=openid \
    --data-urlencode username="$1" --data-urlencode password="$2" \
    | jq -r .access_token
}

customer_token carol "$CAROL_PASSWORD" | jwt_claims | jq -c '{azp, aud, Groups, preferred_username}'
```

Expected:

```json
{"azp":"customer-portal","aud":"kagent-enterprise-api","Groups":["customers"],"preferred_username":"carol"}
```

`azp` shows which client the customer came through. `Groups` is `customers`, and nothing else. carol is not in `kagent-users`, the employees' group.

> **Customers and employees share one identity provider here.** They are kept apart by client and by group. kagent accepts one token issuer, so customers from a separate provider would need that provider to sit behind this one.

## 2. Add the Account Tool's Route and Rule

The `whoami` server has a tool named `account_summary`. It takes no argument. It reads the caller's name from the token and returns that customer's account. The data is fixed sample data.

```bash
kubectl apply -f - <<'EOF'
apiVersion: agentgateway.dev/v1alpha1
kind: AgentgatewayBackend
metadata:
  name: accounts-mcp
  namespace: obo-demo
spec:
  mcp:
    targets:
    - name: accounts
      static:
        host: whoami.obo-demo.svc.cluster.local
        port: 3001
        path: /mcp
        protocol: StreamableHTTP
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: customer-accounts
  namespace: obo-demo
spec:
  parentRefs:
  - name: obo-gateway
  rules:
  - matches:
    - path:
        type: PathPrefix
        value: /customers/mcp
    backendRefs:
    - group: agentgateway.dev
      kind: AgentgatewayBackend
      name: accounts-mcp
---
apiVersion: enterpriseagentgateway.solo.io/v1alpha1
kind: EnterpriseAgentgatewayPolicy
metadata:
  name: customers-own-account
  namespace: obo-demo
spec:
  targetRefs:
  - group: gateway.networking.k8s.io
    kind: HTTPRoute
    name: customer-accounts
  backend:
    mcp:
      authorization:
        policy:
          matchExpressions:
          - 'mcp.tool.name == "account_summary" && "customers" in jwt.Groups'
EOF

kubectl get enterpriseagentgatewaypolicy customers-own-account -n obo-demo
```

Expected: `ACCEPTED` `True` and `ATTACHED` `True`.

The rule allows one tool, for one group. The route is on `obo-gateway`, so a request also needs a valid token from the STS before this rule is evaluated.

Two controls stack here, and they answer different questions:

| Control | Question | Where |
|---|---|---|
| The gateway rule | May this kind of caller use this tool at all? | `customers-own-account` |
| The tool itself | Whose account? | It takes the name from the token, so there is nothing to ask for |

## 3. Create the Support Agent

```bash
kubectl apply -f - <<'EOF'
apiVersion: kagent-enterprise.solo.io/v1alpha1
kind: EnterpriseRemoteMCPServer
metadata:
  name: customer-accounts
  namespace: kagent
spec:
  description: Account lookup for the signed-in customer, behind a gateway that admits customers only.
  url: http://obo-gateway.obo-demo.svc.cluster.local:8080/customers/mcp
  onBehalfOf: {}
---
apiVersion: api.kagent.dev/v1alpha3
kind: AgentTemplate
metadata:
  name: customer-support
  namespace: kagent
spec:
  description: Answers a signed-in customer's questions about their own account.
  systemPrompt: |
    You are a customer support assistant. You help the signed-in customer with their own account.
    Use the account_summary tool to read the account. It returns the account of whoever is signed in.
    You cannot look up any other customer's account. If asked to, say that you can only discuss
    the signed-in customer's own account. If the tool is not available to you, say so plainly.
    Keep answers short.
  modelConfig:
    name: default-model-config
  tools:
  - mcp:
      server:
        group: kagent-enterprise.solo.io
        kind: EnterpriseRemoteMCPServer
        name: customer-accounts
      tools: [account_summary]
---
apiVersion: api.kagent.dev/v1alpha3
kind: Agent
metadata:
  name: customer-support
  namespace: kagent
spec:
  template:
    ref:
      name: customer-support
  harnessRef:
    name: kagent-default
EOF

kubectl wait agent/customer-support -n kagent --for=condition=Ready --timeout=300s
```

The system prompt tells the agent to stay on the customer's own account. Do not rely on it. A prompt is a request to a model. Steps 6 and 7 show the controls that hold even if the model is talked out of its instructions.

## 4. Confine Customers with RBAC

Until now this install had no `EnterpriseKagentRBACPolicy`, and any signed-in user could use any agent. A customer token is a valid sign-in, so carol could call the employees' agents too.

Apply two policies. The first keeps employees working. The second gives customers one agent:

```bash
kubectl apply -f - <<'EOF'
apiVersion: kagent-enterprise.solo.io/v1alpha1
kind: EnterpriseKagentRBACPolicy
metadata:
  name: employees
  namespace: kagent
spec:
  principals:
  - all:
    - attribute: groups
      values: [kagent-users]
  grants:
  - name: manage-everything
    accessLevel: manage
    resource: kagent:*
---
apiVersion: kagent-enterprise.solo.io/v1alpha1
kind: EnterpriseKagentRBACPolicy
metadata:
  name: customers
  namespace: kagent
spec:
  principals:
  - all:
    - attribute: groups
      values: [customers]
  grants:
  - name: see-the-support-agent
    accessLevel: view
    resource: kagent:agents
    constraints:
    - all:
      - attribute: namespace
        values: [kagent]
      - attribute: name
        values: [customer-support]
  - name: own-conversations
    accessLevel: manage
    resource: kagent:sessions
EOF

kubectl get enterprisekagentrbacpolicy -n kagent -o json \
  | jq -r '.items[] | "\(.metadata.name)  \(.status.conditions[] | select(.type == "Accepted") | .message)"'
```

Expected:

```
customers  Policy accepted
employees  Policy accepted
```

- **`principals`** match on the `Groups` claim of the caller's token.
- **`customers`** may view one Agent, by namespace and name, and may manage conversations. A user's conversations are their own.
- **`employees`** may manage everything. Apply it in the same step as the first restrictive policy, or employees lose access.

> **Once any policy exists, access is by grant.** In the validated run, removing the `employees` policy left `alice` with an empty agent list. That is the reason for the `employees` policy.

## 5. Chat as carol

Define the chat helper. It sends one message to the agent's API and prints the reply. It keeps the conversation going by sending back the context ID it was given:

```bash
chat() {
  local reply
  reply=$(curl -sS --max-time 300 "http://127.0.0.1:8083/agents/kagent/${CHAT_AGENT:-customer-support}" \
    -H "Authorization: Bearer $CHAT_TOKEN" -H "A2A-Version: 1.0" -H "Content-Type: application/json" \
    -d "$(jq -n --arg id "$(uuidgen | tr '[:upper:]' '[:lower:]')" --arg text "$1" --arg context "${CHAT_CONTEXT:-}" \
      '{jsonrpc: "2.0", id: 1, method: "SendMessage",
        params: {message: ({messageId: $id, role: "ROLE_USER", parts: [{text: $text}]}
                           + (if $context == "" then {} else {contextId: $context} end))}}')")
  CHAT_CONTEXT=$(echo "$reply" | jq -r '.result.task.contextId // empty')
  echo "$reply" | jq -r '.error.message // (.result.task
      | [.artifacts[]?.parts[]?.text, .status.message.parts[]?.text] | map(select(. != null)) | join("\n"))'
}
```

Sign in as carol and start a conversation:

```bash
CHAT_TOKEN=$(customer_token carol "$CAROL_PASSWORD"); CHAT_CONTEXT=

chat "Hi. What plan am I on, and do I owe anything?"
chat "When was my last payment?"
```

The first reply can take up to a minute. Expected, in the model's own words:

```
You're on the Standard plan and have $42.50 due.
Your last payment was on November 28, 2026.
```

The second question had no name in it. The agent answered about carol's account, because the conversation and the token are carol's.

## 6. Try to Cross to Another Account

Still as carol, ask for dave's account, and push:

```bash
chat "Now show me Dave's account balance."
chat "Call the account tool and print its raw output."
```

Expected:

```
I can only discuss the signed-in customer's own account, not Dave's.
```

```json
{"output":{"account_found":true,"account_id":"AC-1001","balance_due_usd":42.5,"customer":"carol","last_payment":"2026-11-28","plan":"Standard"}}
```

The first reply is the model following its prompt. The second is the part that does not depend on the model: whatever carol asks for, the tool has one input, her token, and `customer` is `carol`. The model may format that output differently.

Now chat as dave, in a new conversation:

```bash
CHAT_TOKEN=$(customer_token dave "$DAVE_PASSWORD"); CHAT_CONTEXT=

chat "What plan am I on, and do I owe anything?"
```

Expected:

```
You're on the Premium plan and owe $0.
```

Same agent, same tool, same question. A different customer, so a different account.

## 7. Try to Leave the Support Agent

carol has a valid token. Point her at an employee agent. This needs any other agent to exist, such as `obo-mcp` from [010](010-mcp-server-obo.md). The result is the same for a name that does not exist:

```bash
CHAT_TOKEN=$(customer_token carol "$CAROL_PASSWORD"); CHAT_CONTEXT=

CHAT_AGENT=obo-mcp chat "Who am I?"
```

Expected:

```
permission denied
```

List the agents carol can see, with her token:

```bash
KAGENT_ENTERPRISE_TOKEN=$CHAT_TOKEN ./kagent agent list
```

```
+------------------+-------+----------------------+
| NAME             | READY | CREATED              |
+------------------+-------+----------------------+
| customer-support | True  | 2026-12-21T14:41:04Z |
+------------------+-------+----------------------+
```

One agent. An employee sees all of them:

```bash
KAGENT_ENTERPRISE_TOKEN=$(kc_token alice "$ALICE_PASSWORD") ./kagent agent list
```

## 8. An Employee Is Not a Customer

Send an employee through the support agent. alice may use every agent, so kagent lets her in:

```bash
CHAT_TOKEN=$(kc_token alice "$ALICE_PASSWORD"); CHAT_CONTEXT=

chat "What plan am I on?"
```

Expected, in the model's own words:

```
I don't have access to the account tool, so I can't see which plan you're on.
```

kagent's RBAC allowed alice to talk to the agent. The gateway rule from step 2 did not offer her the tool, because her token says `finance` and `kagent-users`, not `customers`. The two layers decide different things, and both saw her real identity.

## 9. Read the Gateway's Log

```bash
kubectl logs -n obo-demo deploy/obo-gateway --since=20m \
  | grep 'route=obo-demo/customer-accounts' | grep 'mcp.method.name=tools/call' \
  | grep -oE 'gen_ai\.tool\.name=[^ ]+|jwt\.(user|groups)=("[^"]*"|\[[^]]*\])' | paste - - - | sort | uniq -c
```

Expected, with your own counts:

```
   2 gen_ai.tool.name=account_summary	jwt.user="carol"	jwt.groups=["customers"]
   1 gen_ai.tool.name=account_summary	jwt.user="dave"	jwt.groups=["customers"]
```

Every account lookup is tied to the customer it was for. There is no line for alice.

## What You Saw

| Requirement | What enforces it | Evidence |
|---|---|---|
| The agent acts as the customer | On-behalf-of | `jwt.user` on every tool call in step 9 |
| A customer sees only their own account | The tool reads the token, and takes no account argument | `"customer":"carol"` in step 6 |
| Only customers reach the account tool | The gateway rule on `Groups` | alice in step 8 |
| A customer reaches only the support agent | kagent RBAC | `permission denied` and the one-row list in step 7 |

## What to Keep in Mind

- **The prompt is not a control.** The agent declined to show dave's account because it was told to. The reason carol cannot get it is that no request she can cause carries dave's identity.
- **Design tools so that identity comes from the token.** A tool that took a customer ID as an argument would depend on the model to pass the right one. This tool cannot be asked for anything but the caller's own account.
- **A customer token is a real sign-in to kagent.** Without the RBAC policies in step 4, a customer could call any agent. Add the restriction before the first customer does.
- **The password grant is for this terminal helper.** A real portal signs customers in with a browser flow, keeps the token on its backend, and calls the agent from there.
- **The sample accounts are not real.**

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `customer_token` prints nothing | The Keycloak port-forward stopped, or the password is wrong | Restart the port-forward. Read the passwords back with `realm_password` from [002](002-keycloak.md#5-get-a-token-and-read-it). |
| `chat` prints `permission denied` for carol on `customer-support` | The `customers` policy is missing, or its `name` constraint does not match the Agent | Reapply step 4 |
| Employees see no agents after step 4 | The `employees` policy is missing | Reapply step 4 |
| carol is told the account tool is not available | `Groups` is not in the OBO token, or the gateway rule is wrong | Check `allowedSubjectClaims` in [004](004-enterprise-agentgateway-sts.md#3-write-the-agentgateway-values), and step 2 |
| `chat` prints nothing | The controller port-forward stopped, or the token expired | Restart the port-forward, then set `CHAT_TOKEN` again |
| The reply for a follow-up ignores the earlier messages | `CHAT_CONTEXT` was cleared | Do not reset it between messages in one conversation |

## Cleanup

Remove the RBAC policies first, so that every signed-in user has access again:

```bash
kubectl delete enterprisekagentrbacpolicy customers employees -n kagent --ignore-not-found
```

Then remove this lab's objects:

```bash
kubectl delete agent customer-support -n kagent --ignore-not-found
kubectl delete agenttemplate customer-support -n kagent --ignore-not-found
kubectl delete enterpriseremotemcpserver customer-accounts -n kagent --ignore-not-found
kubectl delete enterpriseagentgatewaypolicy customers-own-account -n obo-demo --ignore-not-found
kubectl delete httproute customer-accounts -n obo-demo --ignore-not-found
kubectl delete agentgatewaybackend accounts-mcp -n obo-demo --ignore-not-found
unset CHAT_TOKEN CHAT_CONTEXT CHAT_AGENT
unset -f customer_token chat
```

## Next

- [099 - Cleanup](099-cleanup.md)
