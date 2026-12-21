# Deploy Keycloak

The second mandatory setup lab. Keycloak is the OIDC provider for the workshop. Every user token starts here.

Keycloak does three jobs:

- It signs users in to the kagent UI and the `kagent` CLI.
- It issues the access token that kagent validates on every request.
- It publishes the signing keys that the token exchange service uses to check that token before it exchanges it.

kagent never issues the first token. It only checks it.

## Lab Objectives

- Run Keycloak in the cluster with a `kagent` realm
- Create two employees, `alice` and `bob`, in different groups, so that later labs can show two different identities
- Create two customers, `carol` and `dave`, for the customer-facing use case
- Create the clients: one for the controller, one for the UI, one for the CLI, and one for customers
- Get a token and read its claims

## Prerequisites

- [001 - Create the Kind Cluster](001-kind-cluster.md), in the same terminal
- The cluster can pull `quay.io/keycloak/keycloak`
- Local port `8180` is free

## What Gets Installed

| Object | Namespace | Purpose |
|---|---|---|
| Keycloak Deployment and Service | `keycloak` | The OIDC issuer |
| `keycloak-admin` Secret | `keycloak` | The Keycloak admin password |
| `keycloak-realm` Secret | `keycloak` | The realm that Keycloak imports at startup |

## 1. Set the Lab Variables

```bash
export ALICE_PASSWORD=$(openssl rand -hex 16)
export BOB_PASSWORD=$(openssl rand -hex 16)
export CAROL_PASSWORD=$(openssl rand -hex 16)
export DAVE_PASSWORD=$(openssl rand -hex 16)
export OIDC_CLIENT_SECRET=$(openssl rand -hex 16)
export KEYCLOAK_ADMIN_PASSWORD=$(openssl rand -hex 16)
```

The commands below send these into Secrets. Nothing writes them to disk.

## 2. Write the Realm Template

The template holds placeholders, not values:

```bash
cat > kagent-realm.json.tmpl <<'EOF'
{
  "realm": "kagent",
  "enabled": true,
  "accessTokenLifespan": 1800,
  "groups": [
    { "name": "kagent-users" },
    { "name": "finance" },
    { "name": "engineering" },
    { "name": "customers" }
  ],
  "users": [
    {
      "username": "alice",
      "enabled": true,
      "email": "alice@example.com",
      "emailVerified": true,
      "firstName": "Alice",
      "lastName": "Demo",
      "credentials": [
        { "type": "password", "value": "${ALICE_PASSWORD}", "temporary": false }
      ],
      "groups": ["/kagent-users", "/finance"]
    },
    {
      "username": "bob",
      "enabled": true,
      "email": "bob@example.com",
      "emailVerified": true,
      "firstName": "Bob",
      "lastName": "Demo",
      "credentials": [
        { "type": "password", "value": "${BOB_PASSWORD}", "temporary": false }
      ],
      "groups": ["/kagent-users", "/engineering"]
    },
    {
      "username": "carol",
      "enabled": true,
      "email": "carol@example.com",
      "emailVerified": true,
      "firstName": "Carol",
      "lastName": "Customer",
      "credentials": [
        { "type": "password", "value": "${CAROL_PASSWORD}", "temporary": false }
      ],
      "groups": ["/customers"]
    },
    {
      "username": "dave",
      "enabled": true,
      "email": "dave@example.com",
      "emailVerified": true,
      "firstName": "Dave",
      "lastName": "Customer",
      "credentials": [
        { "type": "password", "value": "${DAVE_PASSWORD}", "temporary": false }
      ],
      "groups": ["/customers"]
    }
  ],
  "clients": [
    {
      "clientId": "kagent-backend",
      "enabled": true,
      "publicClient": false,
      "secret": "${OIDC_CLIENT_SECRET}",
      "standardFlowEnabled": true,
      "directAccessGrantsEnabled": false,
      "redirectUris": ["http://localhost:8080/*", "http://127.0.0.1:8080/*"],
      "webOrigins": ["+"]
    },
    {
      "clientId": "kagent-ui",
      "enabled": true,
      "publicClient": true,
      "standardFlowEnabled": true,
      "directAccessGrantsEnabled": true,
      "redirectUris": ["http://localhost:8080/*", "http://127.0.0.1:8080/*"],
      "webOrigins": ["+"],
      "attributes": {
        "pkce.code.challenge.method": "S256",
        "post.logout.redirect.uris": "+"
      },
      "protocolMappers": [
        {
          "name": "groups",
          "protocol": "openid-connect",
          "protocolMapper": "oidc-group-membership-mapper",
          "config": {
            "claim.name": "Groups",
            "full.path": "false",
            "id.token.claim": "true",
            "access.token.claim": "true",
            "userinfo.token.claim": "true"
          }
        },
        {
          "name": "kagent-api-audience",
          "protocol": "openid-connect",
          "protocolMapper": "oidc-audience-mapper",
          "config": {
            "included.custom.audience": "kagent-enterprise-api",
            "access.token.claim": "true",
            "id.token.claim": "false"
          }
        }
      ]
    },
    {
      "clientId": "kagent-cli",
      "enabled": true,
      "publicClient": true,
      "standardFlowEnabled": false,
      "directAccessGrantsEnabled": false,
      "attributes": {
        "oauth2.device.authorization.grant.enabled": "true"
      },
      "protocolMappers": [
        {
          "name": "groups",
          "protocol": "openid-connect",
          "protocolMapper": "oidc-group-membership-mapper",
          "config": {
            "claim.name": "Groups",
            "full.path": "false",
            "id.token.claim": "true",
            "access.token.claim": "true",
            "userinfo.token.claim": "true"
          }
        },
        {
          "name": "kagent-api-audience",
          "protocol": "openid-connect",
          "protocolMapper": "oidc-audience-mapper",
          "config": {
            "included.custom.audience": "kagent-enterprise-api",
            "access.token.claim": "true",
            "id.token.claim": "false"
          }
        }
      ]
    },
    {
      "clientId": "customer-portal",
      "enabled": true,
      "publicClient": true,
      "standardFlowEnabled": false,
      "directAccessGrantsEnabled": true,
      "protocolMappers": [
        {
          "name": "groups",
          "protocol": "openid-connect",
          "protocolMapper": "oidc-group-membership-mapper",
          "config": {
            "claim.name": "Groups",
            "full.path": "false",
            "id.token.claim": "true",
            "access.token.claim": "true",
            "userinfo.token.claim": "true"
          }
        },
        {
          "name": "kagent-api-audience",
          "protocol": "openid-connect",
          "protocolMapper": "oidc-audience-mapper",
          "config": {
            "included.custom.audience": "kagent-enterprise-api",
            "access.token.claim": "true",
            "id.token.claim": "false"
          }
        }
      ]
    }
  ]
}
EOF
```

What the realm sets up:

| Client | Type | Used by | Grant |
|---|---|---|---|
| `kagent-backend` | Confidential | The kagent controller | Authorization code |
| `kagent-ui` | Public | The kagent UI, in the browser | Authorization code with PKCE. Password grant is also on, so this lab can get a token with `curl`. |
| `kagent-cli` | Public | `kagent auth login` | Device authorization |
| `customer-portal` | Public | Customers, in [042](042-customer-facing-agent.md) | Password grant, for that lab's terminal helper |

- `kagent-ui`, `kagent-cli`, and `customer-portal` tokens carry the audience `kagent-enterprise-api`. kagent accepts only tokens with that audience by default.
- Both also carry a `Groups` claim, the claim name kagent reads groups from by default. `alice` is in `finance` and `bob` is in `engineering`. `carol` and `dave` are in `customers` only.
- Access tokens last 30 minutes.

> **Do not replace the clients' default scopes.** Keycloak puts `sub` in its built-in `basic` scope and `preferred_username` in `profile`. A client that lists its own `defaultClientScopes` without them gets tokens with no `sub`, and kagent API calls then fail with `Failed to read the Agent authorization scope`. The mappers above sit on the clients instead, which keeps the built-in scopes.

## 3. Deploy Keycloak

Create the namespace and the two Secrets. `envsubst` fills in the template on the way:

```bash
kubectl create namespace keycloak

kubectl create secret generic keycloak-admin -n keycloak \
  --from-literal=password="${KEYCLOAK_ADMIN_PASSWORD:?run step 1}"

envsubst '${ALICE_PASSWORD} ${BOB_PASSWORD} ${CAROL_PASSWORD} ${DAVE_PASSWORD} ${OIDC_CLIENT_SECRET}' < kagent-realm.json.tmpl \
  | kubectl create secret generic keycloak-realm -n keycloak --from-file=kagent-realm.json=/dev/stdin
```

Deploy it:

```bash
kubectl apply -f - <<'EOF'
apiVersion: apps/v1
kind: Deployment
metadata:
  name: keycloak
  namespace: keycloak
spec:
  replicas: 1
  selector:
    matchLabels:
      app: keycloak
  template:
    metadata:
      labels:
        app: keycloak
    spec:
      containers:
      - name: keycloak
        image: quay.io/keycloak/keycloak:26.8.1
        args: ["start-dev", "--import-realm"]
        env:
        - name: KC_BOOTSTRAP_ADMIN_USERNAME
          value: admin
        - name: KC_BOOTSTRAP_ADMIN_PASSWORD
          valueFrom:
            secretKeyRef:
              name: keycloak-admin
              key: password
        - name: KC_HEALTH_ENABLED
          value: "true"
        - name: KC_HOSTNAME
          value: http://keycloak.keycloak.svc.cluster.local:8180
        ports:
        - name: http
          containerPort: 8080
        - name: management
          containerPort: 9000
        readinessProbe:
          httpGet:
            path: /health/ready
            port: management
          initialDelaySeconds: 20
          periodSeconds: 5
          failureThreshold: 60
        resources:
          requests:
            cpu: 250m
            memory: 512Mi
          limits:
            cpu: "2"
            memory: 1Gi
        volumeMounts:
        - name: realm
          mountPath: /opt/keycloak/data/import
          readOnly: true
      volumes:
      - name: realm
        secret:
          secretName: keycloak-realm
---
apiVersion: v1
kind: Service
metadata:
  name: keycloak
  namespace: keycloak
spec:
  selector:
    app: keycloak
  ports:
  - name: http
    port: 8180
    targetPort: http
EOF

kubectl rollout status deploy/keycloak -n keycloak --timeout=10m
```

> **`KC_HOSTNAME` fixes the issuer.** Every token's `iss` is `http://keycloak.keycloak.svc.cluster.local:8180/realms/kagent`, whatever address you reach Keycloak on. A token you get through a port-forward on your laptop therefore matches the issuer that kagent and the token exchange service check inside the cluster.

> **`start-dev` is for this workshop only.** It keeps state in memory and serves plain HTTP. If the pod restarts, Keycloak imports the realm again with new signing keys, and `alice` and `bob` get new user IDs. See [Troubleshooting](#troubleshooting).

## 4. Reach Keycloak from Your Laptop

In a second terminal, forward Keycloak and leave it running:

```bash
kubectl port-forward -n keycloak svc/keycloak 8180:8180
```

The browser and the `kagent` CLI follow redirects to the issuer URL. Make that name resolve to your laptop:

```bash
echo "127.0.0.1 keycloak.keycloak.svc.cluster.local" | sudo tee -a /etc/hosts
```

Check both:

```bash
curl -fsS http://keycloak.keycloak.svc.cluster.local:8180/realms/kagent/.well-known/openid-configuration \
  | jq '{issuer, token_endpoint, device_authorization_endpoint}'
```

Expected: all three values start with `http://keycloak.keycloak.svc.cluster.local:8180/realms/kagent`.

## 5. Get a Token and Read It

Define two helpers. `kc_token` runs a password grant on `kagent-ui`. `jwt_claims` decodes a token on your machine:

```bash
kc_token() {
  curl -fsS http://127.0.0.1:8180/realms/kagent/protocol/openid-connect/token \
    -d grant_type=password -d client_id=kagent-ui -d scope=openid \
    --data-urlencode username="$1" --data-urlencode password="$2" \
    | jq -r .access_token
}

jwt_claims() {
  jq -R 'split(".")[1] | gsub("-";"+") | gsub("_";"/") | @base64d | fromjson'
}

kc_token alice "$ALICE_PASSWORD" | jwt_claims | jq '{iss, sub, aud, azp, Groups, preferred_username}'
```

Expected:

```json
{
  "iss": "http://keycloak.keycloak.svc.cluster.local:8180/realms/kagent",
  "sub": "<a UUID>",
  "aud": "kagent-enterprise-api",
  "azp": "kagent-ui",
  "Groups": ["finance", "kagent-users"],
  "preferred_username": "alice"
}
```

Run it again for `bob`:

```bash
kc_token bob "$BOB_PASSWORD" | jwt_claims | jq '{sub, Groups, preferred_username}'
```

The two `sub` values differ. `sub` is how kagent, the token exchange service, and every destination in this workshop tell the two users apart. bob's `Groups` are `engineering` and `kagent-users`. [014](014-authorize-on-identity.md) uses that difference.

> **Never paste a token into a website to decode it.** `jwt_claims` decodes it locally.

> **Lost the passwords?** If you open a new terminal, read them back from the realm Secret:
>
> ```bash
> realm_password() {
>   kubectl get secret keycloak-realm -n keycloak -o jsonpath='{.data.kagent-realm\.json}' \
>     | base64 -d | jq -r --arg user "$1" '.users[] | select(.username == $user) | .credentials[0].value'
> }
> export ALICE_PASSWORD=$(realm_password alice) BOB_PASSWORD=$(realm_password bob)
> export CAROL_PASSWORD=$(realm_password carol) DAVE_PASSWORD=$(realm_password dave)
> ```

## What's in Place After This Lab

| Component | Where | Role |
|---|---|---|
| Keycloak `26.8.1` | `keycloak` namespace | Issuer `http://keycloak.keycloak.svc.cluster.local:8180/realms/kagent` |
| Users `alice` and `bob` | realm `kagent` | Two identities, both in group `kagent-users`. `alice` is also in `finance`, and `bob` in `engineering`. |
| Users `carol` and `dave` | realm `kagent` | Two customers, in group `customers` |
| Clients `kagent-backend`, `kagent-ui`, `kagent-cli`, `customer-portal` | realm `kagent` | Controller, UI, CLI, and customer sign-in |
| `/etc/hosts` line and port-forward on `8180` | your laptop | The issuer URL works from the browser and the CLI |
| `kc_token`, `jwt_claims` | this terminal | Token helpers |

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Keycloak is not Ready after several minutes | The first start builds Keycloak and imports the realm | Wait. The readiness probe allows five minutes. |
| `kc_token` prints nothing, or `curl` exits with 22 | The port-forward stopped, or the password is wrong | Restart the port-forward. Read the passwords back with `realm_password`. |
| The token has no `sub` or no `preferred_username` | The realm was edited and a client lost its built-in scopes | Recreate the `keycloak-realm` Secret from step 2's template, then `kubectl rollout restart deploy/keycloak -n keycloak` |
| After a Keycloak restart, later labs fail with `token exchange denied: invalid_grant` | Keycloak has new signing keys, and the token exchange service still holds the old ones | `kubectl rollout restart deploy/enterprise-agentgateway -n agentgateway-system`, then sign in again |
| The issuer URL does not open in the browser | The `/etc/hosts` line or the port-forward is missing | Redo step 4 |

## Next

- [003 - Install Substrate and kagent](003-install-kagent-substrate.md)
