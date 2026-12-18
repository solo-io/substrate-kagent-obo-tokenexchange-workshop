# Create the Kind Cluster

The first mandatory setup lab. It creates one local Kind cluster that can run Agent Substrate.

Agent Substrate needs the `PodCertificateRequest` and `ClusterTrustBundle` APIs. On Kubernetes 1.35 both are beta and off by default, so the cluster config turns them on.

## Lab Objectives

- Set the versions every later lab uses
- Create a Kind cluster named `kagent-obo` with the certificate feature gates on
- Confirm the cluster serves `PodCertificateRequest` and `ClusterTrustBundle`

## Prerequisites

- Docker, with at least 8 GiB of memory and 4 CPUs available to it. The node used about 5.5 GiB with every lab deployed.
- `kind` v0.30.0 or later
- `kubectl`, `helm` v3, `curl`, `jq`, `openssl`, `envsubst`, `shasum`
- A clone of this repository

## 1. Create the Working Directory

Run these from the repository root:

```bash
export WORKSHOP_DIR=$(pwd)
mkdir -p work && cd work
```

Every lab runs from `work/` in this terminal. The labs write values files, the `kagent` CLI, and the Keycloak realm template there. `work/` is in `.gitignore`.

> **Keep this terminal open.** Later labs reuse its variables. Port-forwards run in other terminals.

## 2. Set the Versions

```bash
export KAGENT_VERSION=2026.12.1
export AGENTGATEWAY_VERSION=v2026.12.0
export AGENTGATEWAY_IMAGE=us-docker.pkg.dev/solo-public/enterprise-agentgateway/agentgateway-enterprise:2026.12.0@sha256:a8c0f90199a36e089af20e8c8dd817ed91e38c8b10970c1889424bdb8c5e36b5
export GATEWAY_API_VERSION=v1.5.1
export KIND_NODE_IMAGE=kindest/node:v1.35.0@sha256:4613778f3cfcd10e615029370f5786704559103cf27bef934597ba562b269661
```

| Variable | What it pins |
|---|---|
| `KAGENT_VERSION` | The Solo Enterprise for kagent CLI and charts. The CLI picks the matching Agent Substrate Enterprise charts itself. |
| `AGENTGATEWAY_VERSION` | The Solo Enterprise for agentgateway charts in [004](004-enterprise-agentgateway-sts.md). They run the token exchange service. |
| `AGENTGATEWAY_IMAGE` | The Enterprise agentgateway proxy that Substrate runs as its egress gateway. It is the build this workshop is validated with. |
| `GATEWAY_API_VERSION` | The Kubernetes Gateway API CRDs |
| `KIND_NODE_IMAGE` | Kubernetes 1.35.0, the version this workshop is validated with |

## 3. Create the Cluster

```bash
cat > kind-config.yaml <<EOF
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
name: kagent-obo
featureGates:
  ClusterTrustBundle: true
  ClusterTrustBundleProjection: true
  PodCertificateRequest: true
runtimeConfig:
  "api/alpha": "false"
  "certificates.k8s.io/v1beta1": "true"
nodes:
  - role: control-plane
    image: ${KIND_NODE_IMAGE}
EOF

kind create cluster --config kind-config.yaml
```

What the config sets:

- **`featureGates`** turn on the three features Substrate needs.
- **`runtimeConfig`** serves `certificates.k8s.io/v1beta1`, where those two APIs live in 1.35. `api/alpha: false` keeps every alpha API off.
- **One node.** It runs the control plane, Substrate, and the worker that hosts the agents.

`kind create cluster` also switches `kubectl` to the new cluster.

## 4. Check the Cluster

```bash
kubectl config current-context
kubectl wait --for=condition=Ready node --all --timeout=120s
kubectl api-resources --api-group=certificates.k8s.io
```

Expected: the context is `kind-kagent-obo`, the node is `Ready`, and the list includes both of these:

```
clustertrustbundles                       certificates.k8s.io/v1beta1   false        ClusterTrustBundle
podcertificaterequests                    certificates.k8s.io/v1beta1   true         PodCertificateRequest
```

> **Check the context before every install.** `kagent install` and `helm` act on the current `kubectl` context. If you switch contexts during the workshop, run `kubectl config use-context kind-kagent-obo` before you continue.

## What's in Place After This Lab

| Component | Where | Role |
|---|---|---|
| Kind cluster `kagent-obo` | Docker | One Kubernetes 1.35.0 node with the certificate APIs on |
| `kind-config.yaml` | `work/` | The cluster config |
| Version variables | this terminal | Used by every later lab |

## Troubleshooting

| Symptom | Fix |
|---|---|
| `kind create cluster` fails with `node(s) already exist for a cluster with the name "kagent-obo"` | A cluster from an earlier run exists. Delete it with `kind delete cluster --name kagent-obo`, or keep using it. |
| `podcertificaterequests` is missing from the API list | The cluster was created without `kind-config.yaml`. Delete it and run step 3 again. |
| The node stays `NotReady` | Docker has too little memory or CPU. Raise the limits in Docker's settings. |

## Next

- [002 - Deploy Keycloak](002-keycloak.md)
