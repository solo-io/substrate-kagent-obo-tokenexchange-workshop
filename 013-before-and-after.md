# Before and After: Three Ways to Authenticate an Agent's Calls

Call the same MCP server from the same agent three times, with three kinds of credential, and compare what the server receives.

This lab answers the first question people ask about on-behalf-of (OBO): why not give the agent a key, or forward the user's token?

| Agent | Credential | Kind |
|---|---|---|
| `cmp-shared-key` | One static key from a Secret, the same for every user | `RemoteMCPServer` with `headersFrom` |
| `cmp-user-token` | The signed-in user's own token, forwarded | `RemoteMCPServer` with `tokenPassthrough` |
| `cmp-obo` | A token exchanged for the user and the agent | `EnterpriseRemoteMCPServer` with `onBehalfOf` |

All three call `whoami` through one gateway that accepts anything. The gateway does not check tokens here, on purpose: the point is to see each credential as the server sees it.

## Lab Objectives

- Put `whoami` behind an HTTPS gateway with no token policy, so that all three credentials reach it
- Create one MCP server reference and one agent per credential
- Ask each agent the same question as the same user
- Compare the four facts the server learns: the user, the agent, who issued the credential, and where else it works

## Prerequisites

- The baseline from [001](001-kind-cluster.md) to [004](004-enterprise-agentgateway-sts.md)
- The lab terminal, in `work/`, with the three keys from [003 step 2](003-install-kagent-substrate.md#2-set-the-license-keys-and-the-model-key) still set. This lab runs `kagent install` again.
- The CLI login and the controller port-forward from [011 steps 1 and 2](011-cli-walkthrough.md#1-forward-the-kagent-api), signed in as `alice`
- The cluster can pull `alpine`

[010](010-mcp-server-obo.md) is not required. This lab creates its own agents.

## What Gets Installed

| Object | Namespace | Purpose |
|---|---|---|
| Secret `compare-gateway-tls` | `obo-demo` | Server certificate from a lab CA |
| Gateway `compare-gateway`, HTTPRoute `compare` | `obo-demo` | HTTPS in front of `whoami`, with no token policy |
| ConfigMap `egress-upstream-ca` | `ate-system` | Public roots plus the lab CA, for Substrate's egress gateway |
| `substrate` Helm release, upgraded | `ate-system` | Points the egress gateway at that ConfigMap |
| Secret `whoami-shared-key` | `kagent` | The static key |
| RemoteMCPServers `cmp-shared-key`, `cmp-user-token` | `kagent` | Two of the three credentials |
| EnterpriseRemoteMCPServer `cmp-obo` | `kagent` | The third |
| AgentTemplates and Agents `cmp-shared-key`, `cmp-user-token`, `cmp-obo` | `kagent` | One agent per credential |

## 1. Create a Lab CA and a Server Certificate

kagent requires an HTTPS URL for `tokenPassthrough`, because that setting sends the user's real token to the destination. So this lab's gateway serves HTTPS.

```bash
openssl req -x509 -sha256 -days 30 -nodes \
  -newkey ec -pkeyopt ec_paramgen_curve:P-256 -pkeyopt ec_param_enc:named_curve \
  -subj "/CN=obo workshop lab CA" -keyout lab-ca.key -out lab-ca.crt \
  -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign"

openssl req -new -sha256 -nodes \
  -newkey ec -pkeyopt ec_paramgen_curve:P-256 -pkeyopt ec_param_enc:named_curve \
  -subj "/CN=compare-gateway.obo-demo.svc.cluster.local" \
  -keyout compare-gateway.key -out compare-gateway.csr

cat > compare-gateway.ext <<'EOF'
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=serverAuth
subjectAltName=DNS:compare-gateway.obo-demo.svc.cluster.local
EOF

openssl x509 -req -sha256 -days 30 -in compare-gateway.csr \
  -CA lab-ca.crt -CAkey lab-ca.key -CAcreateserial \
  -extfile compare-gateway.ext -out compare-gateway.crt
```

> **Keep `ec_param_enc:named_curve`.** macOS ships LibreSSL, which otherwise writes the EC parameters out in full. The flag keeps the key in the named-curve form on both LibreSSL and OpenSSL 3.

## 2. Deploy the Comparison Gateway

```bash
kubectl create secret tls compare-gateway-tls -n obo-demo \
  --cert=compare-gateway.crt --key=compare-gateway.key

kubectl apply -f - <<'EOF'
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata:
  name: compare-gateway
  namespace: obo-demo
spec:
  gatewayClassName: enterprise-agentgateway
  listeners:
  - name: https
    port: 443
    protocol: HTTPS
    tls:
      mode: Terminate
      certificateRefs:
      - name: compare-gateway-tls
    allowedRoutes:
      namespaces:
        from: Same
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: compare
  namespace: obo-demo
spec:
  parentRefs:
  - name: compare-gateway
  rules:
  - matches:
    - path:
        type: PathPrefix
        value: /mcp
    backendRefs:
    - name: whoami
      port: 3001
EOF

kubectl wait gateway/compare-gateway -n obo-demo --for=condition=Programmed --timeout=180s
kubectl rollout status deploy/compare-gateway -n obo-demo --timeout=180s
```

No policy attaches to this gateway. It forwards whatever `Authorization` header arrives.

> **This gateway is for comparison only.** A real destination validates the token it receives, as `obo-gateway` does. Remove this gateway when the lab is done.

## 3. Let the Egress Gateway Trust the Lab CA

Substrate's egress gateway verifies HTTPS destinations against a set of root certificates. The chart value `atenetEgress.upstreamCABundle` replaces that set with a bundle from a ConfigMap. The bundle has to hold the public roots too, or the agents' calls to OpenAI stop verifying.

Take the public roots from an image, and append the lab CA:

```bash
kubectl run public-roots -n obo-demo --rm -i --restart=Never --quiet \
  --image=alpine:3.24.2@sha256:294b683cb724975bec92580e1e685676bd4b50bda910ddb8c51d4cabeaec77e6 \
  -- cat /etc/ssl/certs/ca-certificates.crt > public-roots.pem

cat public-roots.pem lab-ca.crt > egress-roots.pem
grep -c 'BEGIN CERTIFICATE' public-roots.pem egress-roots.pem
```

Expected: `egress-roots.pem` has one certificate more than `public-roots.pem`. In the validated run that was `121` and `122`.

Publish the bundle, then point the Substrate release at it. The new values file layers over the one from [003](003-install-kagent-substrate.md#5-write-the-substrate-values):

```bash
kubectl create configmap egress-upstream-ca -n ate-system --from-file=ca.crt=egress-roots.pem

cat > substrate-trust-values.yaml <<'EOF'
atenetEgress:
  upstreamCABundle:
    configMap: egress-upstream-ca
    key: ca.crt
EOF

cat > kagent-cli.yaml <<EOF
install:
  defaultModelProvider: OpenAI
  kagent:
    valuesFiles: [$(pwd)/kagent-values.yaml]
  substrate:
    valuesFiles: [$(pwd)/substrate-values.yaml, $(pwd)/substrate-trust-values.yaml]
EOF

./kagent --config kagent-cli.yaml install

kubectl rollout status deploy/atenet-egress -n ate-system --timeout=300s
```

Check that the release kept its OBO settings and gained the bundle. This prints names only:

```bash
helm get values substrate -n ate-system -o json \
  | jq -c '.atenetEgress | {upstreamCABundle, exchanges: [.entTokenExchanges[].name], providers: [.extraCredentialProviders[].name]}'
```

```json
{"upstreamCABundle":{"configMap":"egress-upstream-ca","key":"ca.crt"},"exchanges":["sts"],"providers":["caller-token.kagent.dev"]}
```

> **Create the ConfigMap before the install.** The chart documents that the egress gateway pod does not start while the ConfigMap is missing.

## 4. Create the Three MCP Server References

All three point at the same URL. Only the credential differs.

```bash
kubectl create secret generic whoami-shared-key -n kagent \
  --from-literal=authorization="Bearer $(openssl rand -hex 16)"

kubectl apply -f - <<'EOF'
apiVersion: api.kagent.dev/v1alpha3
kind: RemoteMCPServer
metadata:
  name: cmp-shared-key
  namespace: kagent
  labels:
    kagent.dev/discovery: disabled
spec:
  description: whoami, called with one static key that every user shares.
  url: https://compare-gateway.obo-demo.svc.cluster.local/mcp
  headersFrom:
  - name: Authorization
    valueFrom:
      type: Secret
      name: whoami-shared-key
      key: authorization
---
apiVersion: api.kagent.dev/v1alpha3
kind: RemoteMCPServer
metadata:
  name: cmp-user-token
  namespace: kagent
  labels:
    kagent.dev/discovery: disabled
spec:
  description: whoami, called with the signed-in user's own token.
  url: https://compare-gateway.obo-demo.svc.cluster.local/mcp
  tokenPassthrough: true
---
apiVersion: kagent-enterprise.solo.io/v1alpha1
kind: EnterpriseRemoteMCPServer
metadata:
  name: cmp-obo
  namespace: kagent
spec:
  description: whoami, called with a token exchanged for the signed-in user.
  url: https://compare-gateway.obo-demo.svc.cluster.local/mcp
  onBehalfOf: {}
EOF
```

| Field | Credential it selects |
|---|---|
| `headersFrom` with a Secret | A fixed header value. Every request carries the same key, whoever is signed in. |
| `tokenPassthrough: true` | The caller's own token, as the identity provider issued it |
| `onBehalfOf: {}` | A token from the STS, issued for this user, this agent, and this destination |

The label `kagent.dev/discovery: disabled` on the first two stops kagent from listing their tools ahead of time. The agent discovers them during a conversation.

## 5. Create One Agent per Credential

The three templates are the same except for the server they name.

```bash
kubectl apply -f - <<'EOF'
apiVersion: api.kagent.dev/v1alpha3
kind: AgentTemplate
metadata:
  name: cmp-shared-key
  namespace: kagent
spec:
  description: Calls whoami with a shared static key.
  systemPrompt: |
    You are a helpful assistant. When asked who the user is, call the whoami tool.
    Then answer with these four lines and nothing else. Write "none" for a value the tool returns as null:
    User: <user>
    Acting agent: <acting_agent>
    Token issuer: <token_issuer>
    Token audience: <token_audience>
  modelConfig:
    name: default-model-config
  tools:
  - mcp:
      server:
        kind: RemoteMCPServer
        name: cmp-shared-key
      tools: [whoami]
---
apiVersion: api.kagent.dev/v1alpha3
kind: AgentTemplate
metadata:
  name: cmp-user-token
  namespace: kagent
spec:
  description: Calls whoami with the user's own token.
  systemPrompt: |
    You are a helpful assistant. When asked who the user is, call the whoami tool.
    Then answer with these four lines and nothing else. Write "none" for a value the tool returns as null:
    User: <user>
    Acting agent: <acting_agent>
    Token issuer: <token_issuer>
    Token audience: <token_audience>
  modelConfig:
    name: default-model-config
  tools:
  - mcp:
      server:
        kind: RemoteMCPServer
        name: cmp-user-token
      tools: [whoami]
---
apiVersion: api.kagent.dev/v1alpha3
kind: AgentTemplate
metadata:
  name: cmp-obo
  namespace: kagent
spec:
  description: Calls whoami with an exchanged token.
  systemPrompt: |
    You are a helpful assistant. When asked who the user is, call the whoami tool.
    Then answer with these four lines and nothing else. Write "none" for a value the tool returns as null:
    User: <user>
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
        name: cmp-obo
      tools: [whoami]
---
apiVersion: api.kagent.dev/v1alpha3
kind: Agent
metadata:
  name: cmp-shared-key
  namespace: kagent
spec:
  template:
    ref:
      name: cmp-shared-key
  harnessRef:
    name: kagent-default
---
apiVersion: api.kagent.dev/v1alpha3
kind: Agent
metadata:
  name: cmp-user-token
  namespace: kagent
spec:
  template:
    ref:
      name: cmp-user-token
  harnessRef:
    name: kagent-default
---
apiVersion: api.kagent.dev/v1alpha3
kind: Agent
metadata:
  name: cmp-obo
  namespace: kagent
spec:
  template:
    ref:
      name: cmp-obo
  harnessRef:
    name: kagent-default
EOF

kubectl wait agent/cmp-shared-key agent/cmp-user-token agent/cmp-obo -n kagent \
  --for=condition=Ready --timeout=300s
```

## 6. Ask Each Agent the Same Question

You are signed in as `alice`. Ask all three:

```bash
./kagent auth whoami | grep User

for agent in cmp-shared-key cmp-user-token cmp-obo; do
  echo "=== $agent"
  SESSION=$(./kagent agent session create --agent "$agent" -o json | jq -r .session.id)
  ./kagent agent invoke --session "$SESSION" --task "Who am I?"
done
```

Each first call can take up to a minute. Expected:

```
=== cmp-shared-key
User: none
Acting agent: none
Token issuer: none
Token audience: none
=== cmp-user-token
User: alice
Acting agent: none
Token issuer: http://keycloak.keycloak.svc.cluster.local:8180/realms/kagent
Token audience: kagent-enterprise-api
=== cmp-obo
User: alice
Acting agent: actor/kagent/session-01a28afd-26bb-708a-a61d-5ea45d576d41
Token issuer: http://enterprise-agentgateway.agentgateway-system.svc.cluster.local:7777
Token audience: https://compare-gateway.obo-demo.svc.cluster.local
```

Same user, same question, same server. The server learned three different things.

## 7. Compare

| | Shared key | User's own token | On-behalf-of |
|---|---|---|---|
| Does the server know the user? | No | Yes | Yes |
| Does the server know an agent made the call? | No | No | Yes |
| Who issued the credential? | Nobody. It is a string in a Secret. | Your identity provider | The STS |
| Where is it valid? | Wherever that key is accepted, for as long as the key exists | `kagent-enterprise-api`: the kagent API | This destination only |

Read the columns as three answers to "why not":

**Why not a shared key.** The server cannot tell alice from bob, so it cannot authorize or audit per user. Sign in as bob and ask `cmp-shared-key` again: the answer is the same four `none` lines.

**Why not the user's own token.** The server sees alice, but nothing says an agent was involved. Look at the audience too. It is `kagent-enterprise-api`, the audience the kagent API itself accepts in [002](002-keycloak.md#5-get-a-token-and-read-it). The MCP server now holds a token that was issued for a different service. Whoever operates that server, or reads its logs, holds a credential that works beyond it.

**What on-behalf-of changes.** The server sees alice and the agent acting for her. The issuer is the STS, so the server trusts one issuer for every agent. The audience is the server's own origin, so the token is of no use anywhere else.

> **The audience follows the URL.** It is `https://compare-gateway.obo-demo.svc.cluster.local` here, and `http://obo-gateway.obo-demo.svc.cluster.local:8080` in [010](010-mcp-server-obo.md). A default port, such as 443 for HTTPS, is left out.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Every agent fails on its model call after step 3 | The bundle lacks the public roots | Check that `public-roots.pem` is not empty, rebuild `egress-roots.pem`, then `kubectl create configmap egress-upstream-ca -n ate-system --from-file=ca.crt=egress-roots.pem --dry-run=client -o yaml \| kubectl apply -f -` |
| `atenet-egress` does not roll out after step 3 | The ConfigMap `egress-upstream-ca` is missing | Create it, as in step 3 |
| An agent says the `whoami` tool is not available | The call to `compare-gateway` failed | `kubectl logs -n ate-system deploy/atenet-egress --since=10m \| grep compare-gateway \| grep -o 'http.status=[0-9]*.*error="[^"]*"'` |
| That log shows a certificate error | The egress gateway does not trust the lab CA, or the certificate's name does not match the URL | Redo steps 1 to 3. The certificate's `subjectAltName` must equal the host in the URL. |

## Cleanup

Remove the agents and their server references:

```bash
kubectl delete agent cmp-shared-key cmp-user-token cmp-obo -n kagent --ignore-not-found
kubectl delete agenttemplate cmp-shared-key cmp-user-token cmp-obo -n kagent --ignore-not-found
kubectl delete remotemcpserver cmp-shared-key cmp-user-token -n kagent --ignore-not-found
kubectl delete enterpriseremotemcpserver cmp-obo -n kagent --ignore-not-found
kubectl delete secret whoami-shared-key -n kagent --ignore-not-found
```

Remove the comparison gateway:

```bash
kubectl delete httproute compare -n obo-demo --ignore-not-found
kubectl delete gateway compare-gateway -n obo-demo --ignore-not-found
kubectl delete secret compare-gateway-tls -n obo-demo --ignore-not-found
```

Return the Substrate release to the baseline values, then remove the bundle. Keep this order: the egress gateway needs the ConfigMap until the release stops naming it.

```bash
cat > kagent-cli.yaml <<EOF
install:
  defaultModelProvider: OpenAI
  kagent:
    valuesFiles: [$(pwd)/kagent-values.yaml]
  substrate:
    valuesFiles: [$(pwd)/substrate-values.yaml]
EOF

./kagent --config kagent-cli.yaml install
kubectl rollout status deploy/atenet-egress -n ate-system --timeout=300s

kubectl delete configmap egress-upstream-ca -n ate-system --ignore-not-found
```

Remove the local files:

```bash
rm -f lab-ca.key lab-ca.crt lab-ca.srl compare-gateway.key compare-gateway.csr compare-gateway.crt \
  compare-gateway.ext public-roots.pem egress-roots.pem substrate-trust-values.yaml
unset SESSION
```

## Next

- [014 - Authorize on the Exchanged Token](014-authorize-on-identity.md) - use the identity to allow or refuse a call
- [020 - Model On-Behalf-Of](020-model-obo.md)
