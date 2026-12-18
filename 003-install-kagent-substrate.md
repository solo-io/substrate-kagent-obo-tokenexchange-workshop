# Install Substrate and kagent

The third mandatory setup lab. One command, `kagent install`, installs Agent Substrate Enterprise and Solo Enterprise for kagent. Two values files turn on everything on-behalf-of (OBO) needs.

Agent Substrate is the sandbox runtime that kagent runs agents in. Its egress gateway is the Enterprise agentgateway proxy, which is the component that exchanges tokens.

## Lab Objectives

- Download the Solo Enterprise for kagent CLI
- Point kagent at Keycloak for sign-in
- Turn on token propagation, which keeps users' tokens out of agents
- Turn on OBO, and tell Substrate's egress gateway where the token exchange service is
- Install everything with `kagent install`

## Prerequisites

- [002 - Deploy Keycloak](002-keycloak.md), in the same terminal
- A Solo Enterprise for kagent license key
- A Solo Enterprise for agentgateway license key. Substrate's router and egress gateway run the Enterprise agentgateway proxy.
- An OpenAI API key. The workshop is validated with OpenAI as the default model provider.

## What Gets Installed

| Component | Namespace | Helm release |
|---|---|---|
| kagent and enterprise CRDs | cluster-scoped | `kagent-crds` |
| Substrate CRDs | cluster-scoped | `substrate-crds` |
| Agent Substrate certificate controller | `podcertificate-controller-system` | `substrate-podcert` |
| Agent Substrate node agent | `ate-system` | `substrate-atelet` |
| Agent Substrate control plane, including the egress gateway | `ate-system` | `substrate` |
| Evaluation PostgreSQL database | `kagent` | applied by the CLI |
| kagent controller and UI, with worker pool `kagent-default` | `kagent` | `kagent` |

## 1. Download the kagent CLI

These are the download commands from the [installation guide](https://docs.solo.io/kagent/latest/setup/installation/#install-with-cli), with the platform filled in for you:

```bash
OS=$(uname -s | tr '[:upper:]' '[:lower:]')
ARCH=$(uname -m | sed 's/x86_64/amd64/;s/aarch64/arm64/')

curl -sSLO "https://storage.googleapis.com/enterprise-kagent-binaries/v${KAGENT_VERSION}/kagent-${OS}-${ARCH}"
curl -sSLO "https://storage.googleapis.com/enterprise-kagent-binaries/v${KAGENT_VERSION}/kagent-${OS}-${ARCH}.sha256"
shasum -a 256 -c "kagent-${OS}-${ARCH}.sha256"

chmod +x "kagent-${OS}-${ARCH}" && mv "kagent-${OS}-${ARCH}" kagent

./kagent version
```

Expected: the checksum line ends in `OK`, and the version reports `"kagent_version":"2026.12.1"`.

The guide moves the binary to `/usr/local/bin`. This workshop keeps it in `work/` and calls `./kagent`. That keeps it apart from any other `kagent` on your `PATH`, such as the open source CLI.

## 2. Set the License Keys and the Model Key

```bash
export KAGENT_LICENSE_KEY=
export AGENTGATEWAY_LICENSE_KEY=
export OPENAI_API_KEY=
```

`kagent install` reads all three from the environment. They do not go into a values file.

## 3. Create the OIDC Client Secret

The kagent chart reads the `kagent-backend` client secret from a Secret you create:

```bash
kubectl create namespace kagent

kubectl create secret generic kagent-enterprise-oidc-secret -n kagent \
  --from-literal=clientSecret="${OIDC_CLIENT_SECRET:?run 002 step 1}"
```

## 4. Write the kagent Values

```bash
cat > kagent-values.yaml <<'EOF'
enterprise:
  oidc:
    issuer: http://keycloak.keycloak.svc.cluster.local:8180/realms/kagent
    clientId: kagent-backend
    secretRef: kagent-enterprise-oidc-secret
    secretKey: clientSecret
    cli:
      clientId: kagent-cli
    displayNameClaims: [preferred_username]
  tokenPropagation:
    enabled: true
  onBehalfOf:
    tokenExchangeName: sts
EOF
```

| Value | What it does |
|---|---|
| `enterprise.oidc.issuer` | The only issuer kagent accepts tokens from. It replaces the bundled demo login. |
| `enterprise.oidc.clientId`, `secretRef`, `secretKey` | The confidential client the controller uses |
| `enterprise.oidc.cli.clientId` | The client `kagent auth login` signs in with. The CLI reads it from the install. |
| `enterprise.oidc.displayNameClaims` | The tracing pages show `alice`, not a UUID |
| `enterprise.tokenPropagation.enabled` | Sends callers' tokens through the egress gateway, never to agents. Turn it on when you use OBO. |
| `enterprise.onBehalfOf.tokenExchangeName` | Turns OBO on. The name must match an entry in the egress gateway's `entTokenExchanges`, which step 5 creates. While it is empty, OBO is off. |

The UI signs in as client `kagent-ui`, and the API accepts the audience `kagent-enterprise-api`. Both are chart defaults that the realm in [002](002-keycloak.md) matches, so neither is in the file.

> **Token propagation needs `controller.substrateClientCertificate.enabled`.** The chart refuses token propagation without it. `kagent install` sets that value itself.

> **The chart cannot check the exchange name.** The name lives in a different chart. A name the egress gateway does not know makes every OBO call return `403`.

## 5. Write the Substrate Values

```bash
cat > substrate-values.yaml <<EOF
images:
  agentgateway: ${AGENTGATEWAY_IMAGE}

atenetEgress:
  extraCredentialProviders:
    - name: caller-token.kagent.dev
      address: kagent-credential-provider.kagent.svc:8086
      cacheTtl: 0s
  entTokenExchanges:
    - name: sts
      allowSubjectFromActorHeader: false
      actorJwt:
        audiences: [http://enterprise-agentgateway.agentgateway-system.svc.cluster.local:7777/oauth2/token]
        expirationSeconds: 900
      tokenEndpoint:
        host: enterprise-agentgateway.agentgateway-system.svc.cluster.local:7777
        path: /oauth2/token
EOF
```

| Value | What it does |
|---|---|
| `images.agentgateway` | Runs the Enterprise agentgateway proxy as the egress gateway and router. The chart's default is the open source proxy, which cannot exchange tokens. The chart refuses `entTokenExchanges` with that default. |
| `atenetEgress.extraCredentialProviders` | The provider that token propagation requires. The name is fixed, and the address is the kagent release's `kagent-credential-provider` Service. |
| `cacheTtl: 0s` | Required with this provider. The default of 5 minutes could reuse a token that has expired. |
| `entTokenExchanges[].name` | The name that `enterprise.onBehalfOf.tokenExchangeName` selects |
| `actorJwt` | The audience and lifetime of the actor token in the exchange. The audience names the token endpoint. |
| `tokenEndpoint` | Where the token exchange service listens. [004](004-enterprise-agentgateway-sts.md) installs it. The chart allows plain HTTP only for a host that ends in `.svc` or `.svc.cluster.local`. |
| `allowSubjectFromActorHeader: false` | Leave it off when token propagation is on. |

The token endpoint does not exist yet. The egress gateway only calls it when an agent makes an OBO request.

## 6. Run the Install

Check the context first. `kagent install` has no context flag:

```bash
kubectl config current-context
```

Expected: `kind-kagent-obo`.

Write the CLI config and install:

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
```

The install took about four minutes on a first run, and under two once the images were cached. It ends with:

```
Solo Enterprise for kagent installed successfully
```

The CLI installs the Substrate charts with `substrate-values.yaml` merged in, then the kagent chart with `kagent-values.yaml` merged in.

> **See the Helm commands without installing.** `./kagent --config kagent-cli.yaml install --dry-run --output-dir kagent-install` writes `install.sh` and one merged values file per release. Run it before step 6 to review what the CLI is about to apply. It does not need the keys and does not contact the cluster.

> **Running the install again upgrades the same releases.** To change a value, edit the values file and run the same command.

## 7. Check the Install

```bash
helm list -A
kubectl get pods -n kagent
kubectl get workerpool,harness,modelconfig -n kagent
```

Expected:

- Six releases, all `deployed`: `kagent-crds`, `kagent`, `substrate-crds`, `substrate-podcert`, `substrate-atelet`, `substrate`
- Every pod in `kagent` is `Running`
- WorkerPool `kagent-default` has `READY` `1` and `RESOLVED` `True`
- Harnesses `kagent-default`, `claude-default`, and `codex-default`
- ModelConfig `default-model-config` with provider `OpenAI`

Then check that the Service the Substrate values point at exists:

```bash
kubectl get svc kagent-credential-provider -n kagent
```

Expected: the Service exists on port `8086`.

## Which Chart Holds Which Setting

OBO is configured in two charts, and the names have to agree.

| Setting | Chart | Release |
|---|---|---|
| `enterprise.oidc.*` | `kagent-enterprise` | `kagent` |
| `enterprise.tokenPropagation.enabled` | `kagent-enterprise` | `kagent` |
| `enterprise.onBehalfOf.tokenExchangeName` | `kagent-enterprise` | `kagent` |
| `controller.substrateClientCertificate.enabled` | `kagent-enterprise` | `kagent`, set by the CLI |
| `images.agentgateway` | `substrate` (Substrate Enterprise) | `substrate` |
| `atenetEgress.extraCredentialProviders` | `substrate` (Substrate Enterprise) | `substrate` |
| `atenetEgress.entTokenExchanges` | `substrate` (Substrate Enterprise) | `substrate` |
| `tokenExchange.*` | `enterprise-agentgateway` | `enterprise-agentgateway`, in [004](004-enterprise-agentgateway-sts.md) |

## What's in Place After This Lab

| Component | Namespace | Role |
|---|---|---|
| Agent Substrate Enterprise `1.1.0-rc.4` | `ate-system` | Sandbox runtime. Its egress gateway runs Enterprise agentgateway `2026.12.0`. |
| Solo Enterprise for kagent `2026.12.1` | `kagent` | Controller, UI, worker pool `kagent-default` |
| OIDC against Keycloak | `kagent` | Every API and UI call needs a Keycloak token |
| Token propagation | `kagent`, `ate-system` | Callers' tokens go through the egress gateway, never to agents |
| Exchange `sts` | `ate-system` | Points at a token endpoint that [004](004-enterprise-agentgateway-sts.md) installs |
| `kagent`, `kagent-cli.yaml`, the two values files | `work/` | CLI and install inputs |

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `kagent install` stops with `KAGENT_LICENSE_KEY is not set` | A variable from step 2 is empty | Export all three and run the install again |
| The `substrate` release fails with `atenetEgress.entTokenExchanges needs an enterprise images.agentgateway` | `AGENTGATEWAY_IMAGE` was empty when step 5 ran | Rerun [001 step 2](001-kind-cluster.md#2-set-the-versions), then step 5 and step 6 |
| The `kagent` release fails with `enterprise.tokenPropagation.enabled=true needs authenticated callers` | `INSECURE_MODE=true` is set in the values | Remove it. Token propagation and OBO need real sign-in. |
| The controller does not become Ready | Keycloak is not reachable at the issuer URL, or `kagent-enterprise-oidc-secret` is missing | `kubectl rollout status deploy/keycloak -n keycloak`, and check the Secret from step 3 |
| Substrate pods stay in `ContainerCreating` | They are still starting | Wait a few minutes. `kubectl get events -n ate-system --field-selector type=Warning` names anything missing. |
| The install acted on another cluster | The `kubectl` context was not `kind-kagent-obo` | `kubectl config use-context kind-kagent-obo`, then run the install again. Review what the install created on the other cluster before you remove anything there. |

## Next

- [004 - Install Enterprise agentgateway and the Token Exchange Service](004-enterprise-agentgateway-sts.md)
