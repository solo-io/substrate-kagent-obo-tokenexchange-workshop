# Model On-Behalf-Of

Send an agent's model calls through a gateway that sees the signed-in user on every one.

In [010](010-mcp-server-obo.md) the agent's model was called with a shared API key, so OpenAI traffic looked the same for every user. Here the model endpoint is `obo-gateway`. The agent's model calls arrive there with an on-behalf-of (OBO) token. The gateway validates it, logs the user with the token counts and cost, and only then adds the OpenAI key.

`EnterpriseModelConfig` is kagent's `ModelConfig` plus `spec.onBehalfOf`.

```
  Agent ──► Substrate egress gateway ── OBO token ──► obo-gateway ── API key ──► api.openai.com
                    │   ▲                              validates the token
                    ▼   │                              logs user, tokens, cost
                   STS :7777
```

## Lab Objectives

- Add an OpenAI route to `obo-gateway`, with the API key held by the gateway
- Create an `EnterpriseModelConfig` with `onBehalfOf` that points at that route
- Call an agent that uses it, and read the user on each LLM request in the gateway log

## Prerequisites

- The baseline from [001](001-kind-cluster.md) to [004](004-enterprise-agentgateway-sts.md)
- A way to call an agent as a signed-in user: the CLI login from [011](011-cli-walkthrough.md#2-sign-in-as-alice), or the UI from [012](012-ui-walkthrough.md)

[010](010-mcp-server-obo.md) is not required. This lab creates its own agent.

## What Gets Installed

| Object | Namespace | Purpose |
|---|---|---|
| Secret `openai` | `obo-demo` | The OpenAI key, for the gateway only |
| AgentgatewayBackend `openai`, HTTPRoute `openai` | `obo-demo` | Sends `/v1` on `obo-gateway` to OpenAI |
| EnterpriseModelConfig `openai-obo` | `kagent` | A model reached with an OBO token |
| AgentTemplate and Agent `obo-model` | `kagent` | An agent that uses that model |

## 1. Give the Gateway the OpenAI Key

Copy the key from the Secret that `kagent install` created. The pipe does not print it:

```bash
kubectl get secret kagent-openai -n kagent -o jsonpath='{.data.OPENAI_API_KEY}' | base64 -d \
  | kubectl create secret generic openai -n obo-demo --from-file=Authorization=/dev/stdin
```

The gateway reads the key from the Secret's `Authorization` key.

## 2. Add the OpenAI Route

Use the same model as the install's default ModelConfig:

```bash
export MODEL=$(kubectl get modelconfig default-model-config -n kagent -o jsonpath='{.spec.model}')
echo $MODEL

kubectl apply -f - <<EOF
apiVersion: agentgateway.dev/v1alpha1
kind: AgentgatewayBackend
metadata:
  name: openai
  namespace: obo-demo
spec:
  ai:
    provider:
      openai:
        model: ${MODEL}
  policies:
    auth:
      secretRef:
        name: openai
    ai:
      routes:
        /v1/chat/completions: Completions
        /v1/responses: Responses
        "*": Passthrough
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: openai
  namespace: obo-demo
spec:
  parentRefs:
  - name: obo-gateway
  rules:
  - matches:
    - path:
        type: PathPrefix
        value: /v1
    backendRefs:
    - group: agentgateway.dev
      kind: AgentgatewayBackend
      name: openai
EOF

kubectl get agentgatewaybackend openai -n obo-demo \
  -o jsonpath='{.status.conditions[?(@.type=="Accepted")].message}{"\n"}'
```

Expected: `Backend successfully accepted`.

- **`policies.auth.secretRef`** adds the OpenAI key on the way out. The agent never holds it.
- **`policies.ai.routes`** tells the gateway which API format each path carries. kagent's default ModelConfig uses the OpenAI Responses API. Without the `/v1/responses` entry the gateway parses those requests as Chat Completions and returns `400`.
- **The route attaches to `obo-gateway`**, so the `require-obo-token` policy from [004](004-enterprise-agentgateway-sts.md#7-deploy-the-destination-gateway) already covers it. No new policy is needed.

## 3. Create the Model with On-Behalf-Of

```bash
kubectl apply -f - <<EOF
apiVersion: kagent-enterprise.solo.io/v1alpha1
kind: EnterpriseModelConfig
metadata:
  name: openai-obo
  namespace: kagent
spec:
  provider: OpenAI
  model: ${MODEL}
  stream: true
  onBehalfOf: {}
  openAI:
    apiFormat: responses
    baseUrl: http://obo-gateway.obo-demo.svc.cluster.local:8080/v1
EOF

kubectl get enterprisemodelconfig -n kagent
```

- **`baseUrl`** is the gateway route, not `api.openai.com`.
- **`onBehalfOf: {}`** replaces `apiKeySecret`. The object names no Secret at all.

Rules the CRD enforces:

- `onBehalfOf`, `actorJwt`, `apiKeySecret`, and `tokenPassthrough` are mutually exclusive.
- `onBehalfOf` is allowed for providers `Anthropic`, `AzureOpenAI`, `Foundry`, `Mistral`, and `OpenAI`.

> **Same origin as the MCP server, same credential.** `whoami-obo` from [010](010-mcp-server-obo.md) and this model share the origin `http://obo-gateway.obo-demo.svc.cluster.local:8080`. An agent can use both, because both ask for the same kind of credential on the same header. Two objects that ask for different credentials on one origin and header make the Agent fail to compile.

## 4. Create the Agent

```bash
kubectl apply -f - <<'EOF'
apiVersion: api.kagent.dev/v1alpha3
kind: AgentTemplate
metadata:
  name: obo-model
  namespace: kagent
spec:
  description: Reaches its model with a token exchanged for the signed-in user.
  systemPrompt: You are a helpful assistant. Answer in one short sentence.
  modelConfig:
    group: kagent-enterprise.solo.io
    kind: EnterpriseModelConfig
    name: openai-obo
---
apiVersion: api.kagent.dev/v1alpha3
kind: Agent
metadata:
  name: obo-model
  namespace: kagent
spec:
  template:
    ref:
      name: obo-model
  harnessRef:
    name: kagent-default
EOF

kubectl wait agent/obo-model -n kagent --for=condition=Ready --timeout=300s
```

`modelConfig.group` and `modelConfig.kind` select the enterprise kind, the same way the tool binding did in 010.

## 5. Call the Agent

From the CLI, signed in as in [011](011-cli-walkthrough.md#2-sign-in-as-alice):

```bash
./kagent auth whoami

SESSION=$(./kagent agent session create --agent obo-model -o json | jq -r .session.id)
./kagent agent invoke --session "$SESSION" --task "Say hello in five words."
```

Or in the UI from [012](012-ui-walkthrough.md): open **Agents**, select **obo-model**, and send the same message.

Expected: a short greeting, such as `Hello, nice to meet you!`.

That answer came from OpenAI, through a request the gateway accepted only because it carried a valid OBO token for the signed-in user.

## 6. Read the LLM Requests

```bash
kubectl logs -n obo-demo deploy/obo-gateway --since=10m \
  | grep 'route=obo-demo/openai' | grep 'gen_ai.usage.input_tokens' \
  | grep -oE 'http\.path=[^ ]+|http\.status=[0-9]+|gen_ai\.usage\.(input|output)_tokens=[0-9]+|agw\.ai\.usage\.cost\.total=[0-9.]+|jwt\.(user|act)="[^"]*"' \
  | paste - - - - - - -
```

Expected, one line per model call:

```
http.path=/v1/responses	http.status=200	gen_ai.usage.input_tokens=897	gen_ai.usage.output_tokens=63	agw.ai.usage.cost.total=0.001212	jwt.user="bob"	jwt.act="actor/kagent/session-01a28a22-8e1c-7abc-9683-fe9be3e4f5f4"
```

Each LLM request now has an owner. The line ties the tokens used and their cost to a user and to the agent acting for them. With a shared API key, every one of these lines would look the same.

Sign in as the other user and send another message. Then count by user:

```bash
kubectl logs -n obo-demo deploy/obo-gateway --since=30m \
  | grep 'route=obo-demo/openai' | grep -o 'jwt.user="[^"]*"' | sort | uniq -c
```

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| The turn fails with `OpenAI API error: 400 Bad Request`, and the gateway logs `failed to parse Completions request: missing field` | `policies.ai.routes` has no `/v1/responses` entry | Reapply step 2 |
| The turn fails with `400`, and the gateway log shows `http.path=/v1/chat/completions` with `http.status=400` | The model config has no `apiFormat: responses`, and OpenAI refused the Chat Completions request for this model | Reapply step 3 |
| The gateway logs `http.status=401` for `/v1/...` | The request had no valid OBO token | [Troubleshooting in 010](010-mcp-server-obo.md#troubleshooting) |
| Agent condition `ResolvedRefs=False` | `modelConfig` has no `group` and `kind` | Set both, as in step 4 |

## Cleanup

Removes only this lab's objects:

```bash
kubectl delete agent obo-model -n kagent --ignore-not-found
kubectl delete agenttemplate obo-model -n kagent --ignore-not-found
kubectl delete enterprisemodelconfig openai-obo -n kagent --ignore-not-found
kubectl delete httproute openai -n obo-demo --ignore-not-found
kubectl delete agentgatewaybackend openai -n obo-demo --ignore-not-found
kubectl delete secret openai -n obo-demo --ignore-not-found
unset MODEL
```

## Next

- [030 - Egress Policy On-Behalf-Of](030-egress-policy-obo.md)
- [099 - Cleanup](099-cleanup.md)
