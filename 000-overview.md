# On-Behalf-Of in This Workshop

This page has no commands. It says what on-behalf-of (OBO) token exchange is for, which pieces the workshop installs, and where to configure it.

For how the product implements it, see the [Solo Enterprise for kagent documentation](https://docs.solo.io/kagent/latest/).

## The Problem

An agent calls models, MCP servers, and APIs for a person. Those destinations want to know two things: which person, and which agent.

Two shortcuts do not answer both:

- **Give the agent a service credential.** Every user's request then looks the same at the destination. Per-user authorization and audit are gone.
- **Hand the agent the user's token.** The destination sees the user, but not the agent. The agent also holds a credential it could leak or send somewhere else.

OBO token exchange gives the destination a third token. It names the user as the subject and the agent as the actor, and it is valid for one destination only.

[013](013-before-and-after.md) runs all three against the same server and compares the results. [014](014-authorize-on-identity.md) then uses the identity to allow or refuse a call.

## The Three Tokens

The exchange follows [RFC 8693](https://datatracker.ietf.org/doc/html/rfc8693).

| Token | Issued by | Names |
|---|---|---|
| User token (the subject token) | Keycloak | The signed-in user |
| Actor token | Agent Substrate | The agent that is running the conversation |
| OBO token | The token exchange service (STS) in Solo Enterprise for agentgateway | The user as `sub`, and the agent as `act.sub` |

The audience of the OBO token is the origin of the URL the agent called.

## The Flow

```mermaid
sequenceDiagram
    autonumber
    participant U as User (UI or CLI)
    participant KC as Keycloak
    participant K as kagent
    participant A as Agent
    participant E as Agent Substrate egress gateway
    participant S as STS (Enterprise agentgateway)
    participant D as Destination (obo-gateway)

    U->>KC: Sign in
    KC-->>U: User token
    U->>K: Message, with the user token
    K->>A: Message
    A->>E: Tool, model, or API call
    E->>S: Token exchange: user token + actor token
    S-->>E: OBO token
    E->>D: Call, with the OBO token
    D-->>A: Response
```

*One agent call with on-behalf-of, at the level the labs observe it. The user signs in once. Each call the agent makes to an OBO destination arrives there with an exchanged token.*

The user signs in to Keycloak before sending anything:

- **UI.** The browser runs the authorization code flow with PKCE, as client `kagent-ui`.
- **CLI.** `kagent auth login` runs the device authorization grant, as client `kagent-cli`.

[011](011-cli-walkthrough.md) and [012](012-ui-walkthrough.md) run both.

## What Each Piece Is in This Workshop

| Role | Component | Installed in |
|---|---|---|
| Identity provider | Keycloak, realm `kagent` | [002](002-keycloak.md) |
| Agent control plane and UI | Solo Enterprise for kagent | [003](003-install-kagent-substrate.md) |
| Sandbox runtime for agents, with the egress gateway | Agent Substrate Enterprise | [003](003-install-kagent-substrate.md) |
| Token exchange service | Solo Enterprise for agentgateway, port `7777` | [004](004-enterprise-agentgateway-sts.md) |
| Destination that validates OBO tokens | Gateway `obo-gateway` and `whoami` | [004](004-enterprise-agentgateway-sts.md) |

## The Three Places You Can Ask for OBO

All three are `kagent-enterprise.solo.io/v1alpha1` kinds. Each wraps an open source kagent kind and adds `onBehalfOf`.

| Kind | Use it for | Lab |
|---|---|---|
| `EnterpriseRemoteMCPServer` with `spec.onBehalfOf` | An MCP server the agent calls as the user | [010](010-mcp-server-obo.md) |
| `EnterpriseModelConfig` with `spec.onBehalfOf` | A model endpoint that should see the user | [020](020-model-obo.md) |
| `EnterpriseEgressPolicy` with a rule that sets `onBehalfOf` | Any other HTTP API the agent calls | [030](030-egress-policy-obo.md) |

An Agent refers to them with `group: kagent-enterprise.solo.io` and the enterprise `kind`.

## Three Use Cases

OBO fits work that a person asks for. Not every agent has a person behind it, and not every person is an employee. Three labs cover the cases:

| Use case | Identity the destination sees | Lab |
|---|---|---|
| An autonomous agent, started by a schedule | The agent itself. No user, and no exchange. | [040](040-autonomous-agent.md) |
| An agent working with a colleague | The owner of the conversation. A second person can read it, not act in it. | [041](041-working-with-a-colleague.md) |
| An agent talking to a customer | The customer, limited to one agent and to their own data | [042](042-customer-facing-agent.md) |

## What to Keep in Mind

- **The user token's lifetime bounds the exchange.** Access tokens last 30 minutes in this workshop's realm. After that, sign in again and send another message.
- **The destination still has to check the token.** OBO delivers a token. Validating its issuer and audience, and deciding what the user may do, is the destination's job. In this workshop `obo-gateway` does the first part.
- **The workshop's settings are for a laptop.** Keycloak runs in development mode, and traffic to the STS and the destination gateway is plain HTTP inside the cluster.

## Next

- [001 - Create the Kind Cluster](001-kind-cluster.md) - start the setup
- [010 - MCP Server On-Behalf-Of](010-mcp-server-obo.md) - if the setup is done
