# kagent On-Behalf-Of Token Exchange Workshop

A hands-on lab series for **on-behalf-of (OBO) token exchange** with **Solo Enterprise for kagent** on **Agent Substrate**. A user signs in through Keycloak. An agent calls an MCP server, a model, and an HTTP API for that user. Each destination receives a token that names the user as the subject and the agent as the actor. The agent never holds the user's token. The whole workshop runs on one local Kind cluster.

The workshop is built around three ideas:

1. **Four setup labs, once.** [001](001-kind-cluster.md) → [004](004-enterprise-agentgateway-sts.md) create the cluster, Keycloak, Substrate and kagent, and Enterprise agentgateway with its token exchange service.
2. **One agent, two walkthroughs.** [010](010-mcp-server-obo.md) creates an agent with an OBO MCP server. [011](011-cli-walkthrough.md) calls it from the CLI, and [012](012-ui-walkthrough.md) calls it from the UI. Neither walkthrough needs the other.
3. **The before and the after.** [013](013-before-and-after.md) calls one server with a shared key, with the user's own token, and with OBO, and compares what the server learns. [014](014-authorize-on-identity.md) then makes a decision with the identity: two users, one agent, different access.
4. **Three use cases.** [040](040-autonomous-agent.md) runs an agent on a schedule with its own identity. [041](041-working-with-a-colleague.md) brings a second person into a conversation. [042](042-customer-facing-agent.md) puts an agent in front of an external customer.
5. **Independent extension labs.** [020](020-model-obo.md) and [030](030-egress-policy-obo.md) each create their own agent and have their own `## Cleanup`. So do 013 and 014.

Every Helm value, manifest, and command is inline in the lab that uses it. [000](000-overview.md) says what the exchange is for and has no commands.

## Architecture

```mermaid
flowchart LR
    U[User<br/>UI or CLI] -- 1. sign in --> KC[Keycloak]
    U -- 2. message + user token --> C[kagent]
    C -- 3. message --> A[Agent]
    A -- 4. call --> E[Substrate<br/>egress gateway]
    E -- 5. user token + actor token --> S[STS<br/>Enterprise agentgateway]
    S -- 6. OBO token --> E
    E -- 7. call + OBO token --> G[obo-gateway]
    G --> W[whoami<br/>MCP and HTTP]
    G --> O[OpenAI]
```

*What the workshop builds. The user signs in through Keycloak. Calls the agent makes are exchanged at the STS on the way out, and the destination gateway accepts only the exchanged token.*

| Component | Namespace | Role |
|---|---|---|
| Keycloak | `keycloak` | Signs users in and issues the first token |
| Solo Enterprise for kagent | `kagent` | Agent control plane and UI. Signs users in through Keycloak. |
| Agent Substrate Enterprise | `ate-system` | Sandbox runtime for agents, with the egress gateway |
| Solo Enterprise for agentgateway | `agentgateway-system` | The token exchange service (STS), and the controller for the destination gateway |
| `obo-gateway`, `whoami` | `obo-demo` | A destination that accepts only OBO tokens and reports who called |

## Prerequisites

- Docker, with at least 8 GiB of memory and 4 CPUs available to it
- `kind` v0.30.0 or later, `kubectl`, `helm` v3, `curl`, `jq`, `openssl`, `envsubst`, `shasum`
- A Solo Enterprise for kagent license key
- A Solo Enterprise for agentgateway license key, for Substrate's gateways and for the token exchange service
- An OpenAI API key
- A browser, and `sudo` for one `/etc/hosts` line
- Local ports `8080`, `8083`, `8090`, and `8180` free

## Quickstart

```bash
cd substrate-kagent-obo-tokenexchange-workshop
```

Then follow a track:

- [`tracks/cli-track.md`](tracks/cli-track.md) - setup, one agent, and the CLI walkthrough
- [`tracks/ui-track.md`](tracks/ui-track.md) - setup, one agent, and the UI walkthrough

Start at [001](001-kind-cluster.md). It creates `work/`, where every lab runs.

# Table of Contents

- [Concepts](#concepts)
- [Setup (mandatory)](#setup-mandatory)
- [On-Behalf-Of](#on-behalf-of)
- [Use Cases](#use-cases)
- [Cleanup](#cleanup)

---

## Concepts

- [000 - On-Behalf-Of in This Workshop](000-overview.md) - the problem, the three tokens, the flow, and where to configure it

---

## Setup (mandatory)

> Four labs. Run them in order, once, in one terminal.

- [001 - Create the Kind Cluster](001-kind-cluster.md) - Kubernetes 1.35 with `PodCertificateRequest` and `ClusterTrustBundle` on
- [002 - Deploy Keycloak](002-keycloak.md) - realm `kagent`, users `alice` and `bob`, clients for the controller, the UI, and the CLI
- [003 - Install Substrate and kagent](003-install-kagent-substrate.md) - `kagent install` with OIDC, token propagation, and OBO turned on
- [004 - Install Enterprise agentgateway and the Token Exchange Service](004-enterprise-agentgateway-sts.md) - the STS, plus a gateway and a `whoami` server that show the result

---

## On-Behalf-Of

- [010 - MCP Server On-Behalf-Of](010-mcp-server-obo.md) - `EnterpriseRemoteMCPServer` with `onBehalfOf`, and the agent that uses it
- [011 - CLI Walkthrough](011-cli-walkthrough.md) - `kagent auth login`, call the agent, follow the request through three logs, repeat as a second user
- [012 - UI Walkthrough](012-ui-walkthrough.md) - sign in to the UI through Keycloak, chat with the agent, repeat as a second user
- [013 - Before and After](013-before-and-after.md) - the same call with a shared key, with the user's own token, and with OBO: what the server learns each time
- [014 - Authorize on the Exchanged Token](014-authorize-on-identity.md) - a gateway policy on the user's groups: `alice` gets a tool, `bob` does not
- [020 - Model On-Behalf-Of](020-model-obo.md) - `EnterpriseModelConfig` with `onBehalfOf`: every LLM request names its user, with tokens and cost
- [030 - Egress Policy On-Behalf-Of](030-egress-policy-obo.md) - `EnterpriseEgressPolicy` with `onBehalfOf`: an HTTP API called from the agent's shell sees the user

---

## Use Cases

> Three situations, three answers to "whose identity does the agent use?"

| Use case | Who the work is for | Identity at the destination |
|---|---|---|
| [040 - An Autonomous Agent Acting on Its Own Behalf](040-autonomous-agent.md) | Nobody. A schedule starts it. | The agent, as the subject. No user. |
| [041 - An Agent Working with a Colleague](041-working-with-a-colleague.md) | The person who owns the conversation | The owner. A colleague can read a shared conversation, not act in it. |
| [042 - An Agent Talking to a Customer](042-customer-facing-agent.md) | An external customer | The customer, who reaches one agent and their own account only |

---

## Cleanup

- [099 - Cleanup](099-cleanup.md) - delete the cluster, or remove the workshop from it (010, 013, 014, 020, 030, 040, 041, and 042 have their own cleanups too)

---

## Tracks

Curated paths through subsets of the labs. See [`tracks/`](tracks/):

- [`cli-track.md`](tracks/cli-track.md) - cluster → Keycloak → install → STS → one agent → CLI walkthrough
- [`ui-track.md`](tracks/ui-track.md) - cluster → Keycloak → install → STS → one agent → UI walkthrough

---

## What You Can Show With It

- Answer "why not a shared key, or the user's own token?" with a side-by-side result
- Show an MCP server, a model gateway, or an API which person an agent is acting for
- Allow or refuse a tool by the user's groups, at a gateway, with no change to the agent
- Run an agent with no user at all, and have its destination trust the agent itself
- Share a conversation with a colleague without sharing the authority behind it
- Put an agent in front of customers, each confined to one agent and to their own data
- Keep a user's token out of the agent
- Attribute LLM tokens and cost to a user, not to a shared API key
- Give a destination a token that is valid for it alone
- Demonstrate OBO end to end on a laptop, from the UI or from the CLI

## Validated On

| Component | Version |
|---|---|
| Kind | v0.30.0, node image `kindest/node:v1.35.0`, arm64, Docker Desktop |
| Solo Enterprise for kagent, CLI and charts | `2026.12.1` |
| Agent Substrate Enterprise charts, installed by the CLI | `1.1.0-rc.4` |
| Enterprise agentgateway proxy, as Substrate's egress gateway | `agentgateway-enterprise:2026.12.0` |
| Solo Enterprise for agentgateway charts (controller and STS) | `v2026.12.0` |
| Gateway API CRDs | `v1.5.1` |
| Keycloak | `26.8.1` |
| MCP Python SDK, in `whoami` | `2.3.0` on `python:3.13-slim` |
| Default model provider | OpenAI |

Validated on 2026-12-18. Solo Enterprise for agentgateway `v2026.12.1` was published on that date. The workshop pins `2026.12.0`, the version it was validated with.

## Repo Layout

```
substrate-kagent-obo-tokenexchange-workshop/
├── README.md
├── 000-overview.md                     # what OBO is for; no commands
├── 001-kind-cluster.md                 # Kind cluster with the certificate APIs
├── 002-keycloak.md                     # realm, users, clients
├── 003-install-kagent-substrate.md     # kagent install: OIDC, token propagation, OBO
├── 004-enterprise-agentgateway-sts.md  # STS, destination gateway, whoami
├── 010-mcp-server-obo.md               # EnterpriseRemoteMCPServer + agent
├── 011-cli-walkthrough.md              # kagent auth login, invoke, logs
├── 012-ui-walkthrough.md               # browser sign-in, chat
├── 013-before-and-after.md             # shared key vs user's token vs OBO
├── 014-authorize-on-identity.md        # tool access by the user's groups
├── 020-model-obo.md                    # EnterpriseModelConfig
├── 030-egress-policy-obo.md            # EnterpriseEgressPolicy
├── 040-autonomous-agent.md             # use case: scheduled run, agent's own identity
├── 041-working-with-a-colleague.md     # use case: shared conversation
├── 042-customer-facing-agent.md        # use case: external customer, own account only
├── 099-cleanup.md                      # teardown
├── assets/
│   ├── whoami/server.py                # MCP tools and HTTP endpoint that report the caller
│   └── images/                         # UI screenshots for 012, 014, 040, and 041
├── tracks/
│   ├── cli-track.md
│   └── ui-track.md
└── work/                               # created by 001; gitignored
```
