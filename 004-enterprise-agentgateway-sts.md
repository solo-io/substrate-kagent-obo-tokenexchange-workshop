# Install Enterprise agentgateway and the Token Exchange Service

The last mandatory setup lab. It installs Solo Enterprise for agentgateway, which does two jobs in this workshop:

- **Token exchange service (STS).** The controller serves an RFC 8693 token endpoint on port `7777`. It takes a user token and an actor token, and returns one on-behalf-of (OBO) token.
- **Destination gateway.** A Gateway named `obo-gateway` stands in front of everything the agents call. It accepts only tokens the STS issued, and it logs who each request was for.

Behind the gateway runs `whoami`, a small server that reports the identity a request arrived with. It is how the OBO labs show their result.

```
  Agent ──► Substrate egress gateway ── OBO token ──► obo-gateway ──► whoami
                 (ate-system)                          (obo-demo)      /mcp, /whoami
                    │   ▲                              accepts only
       user token   │   │  OBO token                   STS tokens
     + actor token  ▼   │
          enterprise-agentgateway :7777
            (agentgateway-system)
```

## Lab Objectives

- Install the Gateway API CRDs and Solo Enterprise for agentgateway with token exchange on
- Tell the STS which keys to trust for user tokens and for actor tokens
- Deploy `whoami` behind a Gateway that requires an STS token
- Confirm the gateway refuses a request with no token, and a request with a Keycloak token

## Prerequisites

- [003 - Install Substrate and kagent](003-install-kagent-substrate.md), in the same terminal
- `AGENTGATEWAY_LICENSE_KEY` is still set
- The Keycloak port-forward from [002](002-keycloak.md#4-reach-keycloak-from-your-laptop) is running
- The cluster can pull `python:3.13-slim` and `curlimages/curl`, and reach `pypi.org`. The `whoami` pod installs one package when it starts.
- Local port `8090` is free

## What Gets Installed

| Object | Namespace | Purpose |
|---|---|---|
| Gateway API CRDs | cluster-scoped | `Gateway`, `HTTPRoute` |
| `enterprise-agentgateway-crds` and `enterprise-agentgateway` Helm releases | `agentgateway-system` | Controller, and the STS on port `7777` |
| `enterprise-agentgateway-license` Secret | `agentgateway-system` | License key |
| `whoami` Deployment, Service, ConfigMap | `obo-demo` | Reports the caller's identity |
| Gateway `obo-gateway`, HTTPRoute `whoami` | `obo-demo` | The destination the agents call |
| EnterpriseAgentgatewayPolicy `require-obo-token` | `obo-demo` | Requires an STS token, and logs its claims |

## 1. Install the Gateway API CRDs

```bash
kubectl apply -f "https://github.com/kubernetes-sigs/gateway-api/releases/download/${GATEWAY_API_VERSION}/standard-install.yaml"
```

## 2. Create the License Secret

The chart can create this Secret from a Helm value, but then the key is stored in the Helm release. Create it directly:

```bash
kubectl create namespace agentgateway-system

kubectl create secret generic enterprise-agentgateway-license -n agentgateway-system \
  --from-literal=enterprise-agentgateway-license-key="${AGENTGATEWAY_LICENSE_KEY:?Set AGENTGATEWAY_LICENSE_KEY}"
```

## 3. Write the agentgateway Values

```bash
cat > agentgateway-values.yaml <<'EOF'
licensing:
  createSecret: false
  secretName: enterprise-agentgateway-license

tokenExchange:
  enabled: true
  issuer: http://enterprise-agentgateway.agentgateway-system.svc.cluster.local:7777
  tokenExpiration: 5m
  skipMayActClaimValidation: true
  allowedSubjectClaims: [preferred_username, email, Groups]
  subjectValidators:
    - validatorType: remote
      issuer: http://keycloak.keycloak.svc.cluster.local:8180/realms/kagent
      remoteConfig:
        url: http://keycloak.keycloak.svc.cluster.local:8180/realms/kagent/protocol/openid-connect/certs
  actorValidators:
    - validatorType: remote
      issuer: https://idp.ate-system.svc
      remoteConfig:
        url: https://idp.ate-system.svc/openid/v1/jwks
  apiValidators:
    - validatorType: remote
      remoteConfig:
        url: http://keycloak.keycloak.svc.cluster.local:8180/realms/kagent/protocol/openid-connect/certs

controller:
  extraEnv:
    SSL_CERT_DIR: /etc/ate-trust
  extraVolumes:
    - name: ate-trust
      projected:
        sources:
          - clusterTrustBundle:
              signerName: servicedns.podcert.ate.dev/identity
              labelSelector: {}
              path: servicedns-ca.pem
  extraVolumeMounts:
    - name: ate-trust
      mountPath: /etc/ate-trust
      readOnly: true
EOF
```

| Value | What it does |
|---|---|
| `tokenExchange.enabled` | Starts the STS inside the controller, on Service port `7777` |
| `issuer` | The `iss` of every token the STS issues. Its signing keys are at `<issuer>/.well-known/jwks.json`. |
| `tokenExpiration` | The longest an OBO token lasts |
| `subjectValidators` | Who may be the **subject**: a token signed by the Keycloak realm, with that realm as `iss` |
| `actorValidators` | Who may be the **actor**: a token signed by Agent Substrate's issuer, `https://idp.ate-system.svc` |
| `allowedSubjectClaims` | Copies `preferred_username`, `email`, and `Groups` from the user's token into the OBO token. A destination then sees `alice` and her groups, not only a UUID. |
| `skipMayActClaimValidation` | See the note below |
| `apiValidators` | Who may call the STS's own management API. The workshop does not use that API. |
| `controller.extra*` | Mounts the CA bundle that the STS needs to fetch the actor keys over HTTPS from `idp.ate-system.svc` |

> **`skipMayActClaimValidation` is a workshop setting.** By default the STS exchanges only when the user's token carries a `may_act` claim that names the actor. The tokens from this workshop's Keycloak realm carry no such claim, so the workshop turns the check off. Review this setting against your own identity provider before you use it anywhere else.

## 4. Install Enterprise agentgateway

```bash
helm install enterprise-agentgateway-crds \
  oci://us-docker.pkg.dev/solo-public/enterprise-agentgateway/charts/enterprise-agentgateway-crds \
  --version $AGENTGATEWAY_VERSION --namespace agentgateway-system

helm install enterprise-agentgateway \
  oci://us-docker.pkg.dev/solo-public/enterprise-agentgateway/charts/enterprise-agentgateway \
  --version $AGENTGATEWAY_VERSION --namespace agentgateway-system \
  -f agentgateway-values.yaml --wait --timeout 5m
```

Check that the license loaded and the STS started:

```bash
kubectl logs -n agentgateway-system deploy/enterprise-agentgateway \
  | grep -E 'VALID LICENSE|starting token exchange server on' | cut -c1-200
```

Expected: one `VALID LICENSE` line, and `starting token exchange server on ... "address":"0.0.0.0:7777"`.

## 5. Read the STS Metadata

```bash
kubectl run sts-probe -n agentgateway-system --rm -i --restart=Never --quiet \
  --image=curlimages/curl:8.23.0 -- \
  curl -sS http://enterprise-agentgateway.agentgateway-system.svc.cluster.local:7777/.well-known/oauth-authorization-server \
  | jq '{issuer, token_endpoint, grant_types_supported}'
```

Expected:

```json
{
  "issuer": "http://enterprise-agentgateway.agentgateway-system.svc.cluster.local:7777",
  "token_endpoint": "http://enterprise-agentgateway.agentgateway-system.svc.cluster.local:7777/oauth2/token",
  "grant_types_supported": [
    "urn:ietf:params:oauth:grant-type:token-exchange"
  ]
}
```

`token_endpoint` is the host and path that `substrate-values.yaml` gave the egress gateway in [003](003-install-kagent-substrate.md#5-write-the-substrate-values).

## 6. Deploy whoami

[`assets/whoami/server.py`](assets/whoami/server.py) serves one answer two ways: the MCP tool `whoami` at `/mcp`, and `GET /whoami` as JSON. It reads the bearer token on the request and reports the user, the acting agent, the issuer, and the audience. It also has two tools that return fixed sample data, `payroll_summary` and `account_summary`, which [014](014-authorize-on-identity.md) and [042](042-customer-facing-agent.md) use.

The server decodes the token without checking its signature. That is acceptable here only because the gateway in step 7 validates the token first. Do not expose this server directly.

```bash
kubectl create namespace obo-demo

kubectl create configmap whoami-server -n obo-demo \
  --from-file=server.py="${WORKSHOP_DIR:?run 001 step 1}/assets/whoami/server.py"

kubectl apply -f - <<'EOF'
apiVersion: apps/v1
kind: Deployment
metadata:
  name: whoami
  namespace: obo-demo
spec:
  replicas: 1
  selector:
    matchLabels:
      app: whoami
  template:
    metadata:
      labels:
        app: whoami
    spec:
      containers:
      - name: whoami
        image: python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
        command: ["sh", "-c", "pip install --quiet --root-user-action=ignore mcp==2.3.0 && exec python /app/server.py"]
        env:
        - name: PORT
          value: "3001"
        ports:
        - name: http
          containerPort: 3001
        readinessProbe:
          httpGet:
            path: /whoami
            port: http
          periodSeconds: 5
          failureThreshold: 60
        resources:
          requests:
            cpu: 50m
            memory: 128Mi
          limits:
            cpu: 500m
            memory: 256Mi
        volumeMounts:
        - name: server
          mountPath: /app
          readOnly: true
      volumes:
      - name: server
        configMap:
          name: whoami-server
---
apiVersion: v1
kind: Service
metadata:
  name: whoami
  namespace: obo-demo
spec:
  selector:
    app: whoami
  ports:
  - name: http
    port: 3001
    targetPort: http
EOF

kubectl rollout status deploy/whoami -n obo-demo --timeout=5m
```

## 7. Deploy the Destination Gateway

```bash
kubectl apply -f - <<'EOF'
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata:
  name: obo-gateway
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
  name: whoami
  namespace: obo-demo
spec:
  parentRefs:
  - name: obo-gateway
  rules:
  - matches:
    - path:
        type: PathPrefix
        value: /mcp
    - path:
        type: PathPrefix
        value: /whoami
    backendRefs:
    - name: whoami
      port: 3001
---
apiVersion: enterpriseagentgateway.solo.io/v1alpha1
kind: EnterpriseAgentgatewayPolicy
metadata:
  name: require-obo-token
  namespace: obo-demo
spec:
  targetRefs:
  - group: gateway.networking.k8s.io
    kind: Gateway
    name: obo-gateway
  traffic:
    jwtAuthentication:
      mode: Strict
      preserveToken: true
      providers:
      - issuer: http://enterprise-agentgateway.agentgateway-system.svc.cluster.local:7777
        audiences:
        - http://obo-gateway.obo-demo.svc.cluster.local:8080
        jwks:
          remote:
            url: http://enterprise-agentgateway.agentgateway-system.svc.cluster.local:7777/.well-known/jwks.json
  frontend:
    accessLog:
      attributes:
        add:
        - name: jwt.sub
          expression: jwt.sub
        - name: jwt.user
          expression: jwt.preferred_username
        - name: jwt.act
          expression: jwt.act.sub
        - name: jwt.iss
          expression: jwt.iss
        - name: jwt.groups
          expression: jwt.Groups
EOF

kubectl wait gateway/obo-gateway -n obo-demo --for=condition=Programmed --timeout=180s
kubectl get enterpriseagentgatewaypolicy require-obo-token -n obo-demo
```

Expected: the Gateway condition is met, and the policy shows `ACCEPTED` `True` and `ATTACHED` `True`.

What the policy sets:

- **`mode: Strict`** refuses any request without a valid token, with `401`.
- **`issuer` and `jwks`** accept only tokens the STS signed. A Keycloak token fails here, even a valid one.
- **`audiences`** is the gateway's own origin. The audience of an OBO token is the origin of the URL the agent calls, so this value must equal the scheme, host, and port of the URLs in the OBO labs.
- **`preserveToken: true`** forwards the validated token to `whoami`, so it can report the claims.
- **`accessLog.attributes`** adds the user, the user's groups, the acting agent, and the issuer to every request line.

> **`gatewayClassName` is `enterprise-agentgateway`.** The Enterprise controller does not pick up a Gateway with class `agentgateway`.

> **The `obo-gateway` Service is type `LoadBalancer`.** On Kind its external IP stays `<pending>`. The agents reach it by its Service name inside the cluster, so nothing in the workshop needs the external IP.

## 8. Check That the Gateway Refuses Other Tokens

In another terminal, forward the gateway:

```bash
kubectl port-forward -n obo-demo svc/obo-gateway 8090:8080
```

Back in the lab terminal, call `/whoami` with no token, then with a Keycloak token for `alice`:

```bash
curl -sS -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8090/whoami

curl -sS -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8090/whoami \
  -H "Authorization: Bearer $(kc_token alice "$ALICE_PASSWORD")"
```

Expected: `401`, then `401`. The gateway log says why:

```bash
kubectl logs -n obo-demo deploy/obo-gateway --since=2m | grep -o 'error="[^"]*"'
```

```
error="authentication failure: no bearer token found"
error="authentication failure: token uses the unknown key \"
```

The second line stops at the key ID. That key is Keycloak's, and the policy trusts only the STS's keys.

A real Keycloak token for a real user is not enough to call this gateway. Only a token from the STS is. The OBO labs test the accepting path.

You can stop this port-forward.

## What's in Place After This Lab

| Component | Namespace | Role |
|---|---|---|
| Solo Enterprise for agentgateway `v2026.12.0` | `agentgateway-system` | Controller for `enterprise-agentgateway` Gateways |
| STS | `agentgateway-system`, Service `enterprise-agentgateway:7777` | Exchanges a Keycloak user token plus an Agent Substrate actor token for an OBO token |
| `whoami` | `obo-demo` | Reports the identity on a request |
| Gateway `obo-gateway`, policy `require-obo-token` | `obo-demo` | Accepts only STS tokens with audience `http://obo-gateway.obo-demo.svc.cluster.local:8080` |

This is the baseline every lab from 010 on assumes. Do not tear it down between labs.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| The controller pod does not start, or logs no `VALID LICENSE` line | The license Secret is missing, or the key is not valid | Check step 2. After you change the Secret, run `kubectl rollout restart deploy/enterprise-agentgateway -n agentgateway-system`. |
| The Gateway is not `Programmed` | `gatewayClassName` is not `enterprise-agentgateway`, or the controller is not running | Check the class and `kubectl get pods -n agentgateway-system` |
| The policy is not `ACCEPTED` or not `ATTACHED` | A field is wrong, or the target Gateway name does not match | `kubectl get enterpriseagentgatewaypolicy require-obo-token -n obo-demo -o yaml` and read `status.ancestors[].conditions` |
| `whoami` never becomes Ready | The pod cannot reach `pypi.org` | `kubectl logs -n obo-demo deploy/whoami`. Allow egress to PyPI, or build an image with `mcp==2.3.0` installed. |
| Later labs fail with `token exchange denied: invalid_grant` | The STS cannot validate the user token or the actor token | See [Troubleshooting in 010](010-mcp-server-obo.md#troubleshooting) |

## Next

- [000 - On-Behalf-Of in This Workshop](000-overview.md) - read this before the OBO labs if you have not
- [010 - MCP Server On-Behalf-Of](010-mcp-server-obo.md)
