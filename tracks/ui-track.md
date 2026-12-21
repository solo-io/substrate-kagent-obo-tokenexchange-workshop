# Track - On-Behalf-Of from the UI

The path to one on-behalf-of (OBO) call that you can show in a browser: sign in to the kagent UI through Keycloak, chat with an agent, and read who the MCP server saw. Good for a demo to people who do not live in a terminal.

The setup labs still run in a terminal. The walkthrough itself is in the browser.

## Prerequisites

- Docker with 8 GiB of memory, `kind`, `kubectl`, `helm` v3, `curl`, `jq`, `openssl`, `envsubst`, `shasum`
- A Solo Enterprise for kagent license key and a Solo Enterprise for agentgateway license key
- An OpenAI API key
- A browser
- `sudo`, for one `/etc/hosts` line

## Order

1. [000 - On-Behalf-Of in This Workshop](../000-overview.md) - read first, no commands
2. [001 - Create the Kind Cluster](../001-kind-cluster.md)
3. [002 - Deploy Keycloak](../002-keycloak.md)
4. [003 - Install Substrate and kagent](../003-install-kagent-substrate.md)
5. [004 - Install Enterprise agentgateway and the Token Exchange Service](../004-enterprise-agentgateway-sts.md)
6. [010 - MCP Server On-Behalf-Of](../010-mcp-server-obo.md)
7. [012 - UI Walkthrough](../012-ui-walkthrough.md)
8. [099 - Cleanup](../099-cleanup.md)

`kagent install` took about four minutes in the validated run. The first message to a new conversation can take up to a minute while the agent starts.

## Optional Stops

All can be called from the UI, after step 7. Their setup steps use `kubectl`, and 013 and 014 show their commands with the CLI:

- [013 - Before and After](../013-before-and-after.md) - why not a shared key or the user's own token: one server, three credentials, compared
- [014 - Authorize on the Exchanged Token](../014-authorize-on-identity.md) - the same agent gives two users different access
- [020 - Model On-Behalf-Of](../020-model-obo.md) - the agent's LLM calls carry the user
- [030 - Egress Policy On-Behalf-Of](../030-egress-policy-obo.md) - an HTTP API the agent calls from its shell sees the user

Three use cases, each a lab of its own:

- [040 - An Autonomous Agent Acting on Its Own Behalf](../040-autonomous-agent.md) - a scheduled run, with no user. Needs the UI.
- [041 - An Agent Working with a Colleague](../041-working-with-a-colleague.md) - one conversation, two people. Needs 014, the UI, and the CLI.
- [042 - An Agent Talking to a Customer](../042-customer-facing-agent.md) - an external customer and their own account. Needs only the setup labs.

## What You Will Have at the End

Before cleanup:

- A Kind cluster `kagent-obo` with Keycloak, Agent Substrate Enterprise, Solo Enterprise for kagent, and Solo Enterprise for agentgateway
- A kagent UI that signs users in through Keycloak
- An agent, `obo-mcp`, that answers "who am I?" with the signed-in user and the acting agent, as the MCP server received them
- The same answer for `alice` and for `bob`, each with their own identity

## Next

- [CLI track](cli-track.md) - the same flow from the terminal, with every hop's log
