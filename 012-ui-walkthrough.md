# UI Walkthrough

Sign in to the kagent UI through Keycloak, chat with the agent from [010](010-mcp-server-obo.md), and see which user and which agent the MCP server received. Then sign in as a second user and compare.

This is the same flow as [011](011-cli-walkthrough.md), in the browser. Neither lab needs the other.

## Lab Objectives

- Sign in to the kagent UI with the authorization code flow, through Keycloak
- Read your own identity as kagent sees it
- Ask the `obo-mcp` agent who you are, and read the `whoami` tool result
- Find the request in the destination gateway's log
- Sign in as `bob` and confirm the result changes

## Prerequisites

- [010 - MCP Server On-Behalf-Of](010-mcp-server-obo.md)
- The lab terminal from the setup labs, with `ALICE_PASSWORD` and `BOB_PASSWORD` set. [002](002-keycloak.md#5-get-a-token-and-read-it) shows how to read them back.
- The Keycloak port-forward and the `/etc/hosts` line from [002 step 4](002-keycloak.md#4-reach-keycloak-from-your-laptop)
- Local port `8080` is free

## 1. Forward the UI

In another terminal, leave this running:

```bash
kubectl port-forward -n kagent svc/kagent-ui 8080:8080
```

## 2. Sign In as alice

Open `http://localhost:8080`.

The UI has no login form of its own. It sends the browser to Keycloak, as client `kagent-ui`, with a PKCE challenge. The address bar shows `keycloak.keycloak.svc.cluster.local:8180/realms/kagent/...`.

Sign in as `alice`. Print her password in the lab terminal with `echo $ALICE_PASSWORD`.

![Keycloak sign-in page for the kagent realm](assets/images/ui-keycloak-sign-in.png)

Keycloak sends the browser back to `http://localhost:8080/callback` with a code. The UI trades the code for an access token, and the dashboard opens. The bottom-left corner shows **Alice Demo**.

From here on, every request the UI makes to kagent carries alice's token.

## 3. Read Your Identity

Open **Profile** in the left navigation.

![Profile page showing the user ID and the issuer](assets/images/ui-profile.png)

| Field | Value | Where it comes from |
|---|---|---|
| User ID | A UUID | The `sub` claim of alice's token. This is the user the destination will see. |
| Issued by | `http://keycloak.keycloak.svc.cluster.local:8180/realms/kagent` | The `iss` claim |
| Username | `alice` | The `preferred_username` claim |

Note the User ID. Step 5 compares it.

## 4. Ask the Agent

Open **Agents**. The list shows `obo-mcp` on the `kagent-default` Harness.

![Agents page listing obo-mcp](assets/images/ui-agents.png)

Select **obo-mcp**. A new conversation opens. Type this and select **Send**:

```
Who am I, and which agent is acting for me?
```

The first message in a new conversation can take up to a minute while the agent starts. The agent calls the `whoami` tool, then answers:

![Conversation where the agent reports alice as the user](assets/images/ui-whoami-alice.png)

```
User: alice (d602b4d2-e744-4f3f-8a20-8b073c6b4800)
Acting agent: actor/kagent/session-01a28a3a-7d72-758e-999f-28988576b498
Token issuer: http://enterprise-agentgateway.agentgateway-system.svc.cluster.local:7777
Token audience: http://obo-gateway.obo-demo.svc.cluster.local:8080
```

Your IDs differ. This is what the MCP server received:

| Line | Meaning |
|---|---|
| `User` | The subject of the token on the request. It is alice, and the UUID is the User ID from step 3. |
| `Acting agent` | The token's `act.sub`: the agent running this conversation. The ID after `session-` is in the browser's address bar. |
| `Token issuer` | The STS in Enterprise agentgateway. The MCP server never received alice's Keycloak token. |
| `Token audience` | The origin of the MCP server's URL. The token is valid there and nowhere else. |

The **whoami** row above the answer is the tool call. Select it to expand the call.

> **The agent never held alice's token.** The token the MCP server received was issued by the STS, for this one destination.

## 5. Check the Destination's Log

In the lab terminal:

```bash
kubectl logs -n obo-demo deploy/obo-gateway --since=10m \
  | grep 'jwt.user=' \
  | grep -oE 'route=[^ ]+|http\.status=[0-9]+|jwt\.(sub|user|act)="[^"]*"' | paste - - - - -
```

Expected, one line per request:

```
route=obo-demo/whoami	http.status=200	jwt.sub="d602b4d2-e744-4f3f-8a20-8b073c6b4800"	jwt.user="alice"	jwt.act="actor/kagent/session-01a28a3a-7d72-758e-999f-28988576b498"
```

`jwt.sub` equals the User ID on the Profile page. The gateway validated the token's signature, issuer, and audience before it logged this line, so this is the identity a real MCP server could authorize on.

## 6. Sign In as bob

Select **Alice Demo** in the bottom-left corner, then **Sign out**. The browser returns to the Keycloak sign-in page.

Sign in as `bob`, with the password from `echo $BOB_PASSWORD`.

Open **Agents**, select **obo-mcp**, and send the same message:

![Conversation where the agent reports bob as the user](assets/images/ui-whoami-bob.png)

```
User: bob (509db2c8-4291-4f75-8a8e-b123d041c197)
Acting agent: actor/kagent/session-01a28a3b-5179-7500-808d-a8d0deefde0c
Token issuer: http://enterprise-agentgateway.agentgateway-system.svc.cluster.local:7777
Token audience: http://obo-gateway.obo-demo.svc.cluster.local:8080
```

Nothing about the agent changed. The user changed, so the token the MCP server received changed.

bob also does not see alice's conversations in the list. A conversation belongs to the user who started it.

Count the users the destination has seen:

```bash
kubectl logs -n obo-demo deploy/obo-gateway --since=30m | grep -o 'jwt.user="[^"]*"' | sort | uniq -c
```

## What You Saw

| Hop | Evidence |
|---|---|
| User → Keycloak | The redirect to Keycloak and the sign-in page |
| User → kagent | The Profile page shows the token's `sub` and `iss` |
| Token exchange | The tool call succeeded, and the token it arrived with was issued by the STS |
| Destination | `whoami` and the gateway log name the signed-in user and the agent running the conversation |

## Where the UI Stops

Observed on `2026.12.1`:

- The **MCP Servers** page lists `RemoteMCPServer` objects. `whoami-obo` is an `EnterpriseRemoteMCPServer` and does not appear there. The agent's side panel does link to it.
- The **Models** page lists `ModelConfig` objects. The `EnterpriseModelConfig` from [020](020-model-obo.md) does not appear there.

Create and inspect the enterprise kinds with `kubectl`, as the labs do.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| The browser cannot open the Keycloak page | The `/etc/hosts` line or the Keycloak port-forward is missing | Redo [002 step 4](002-keycloak.md#4-reach-keycloak-from-your-laptop) |
| The sign-in returns to the UI, and the UI shows an error or stays signed out | The UI port-forward stopped, or Keycloak restarted during the sign-in | Restart the port-forward from step 1, then open `http://localhost:8080` in a new tab |
| Keycloak signs in the previous user without asking | The browser still has that Keycloak session | Sign out in the UI first, or use a private window |
| The agent answers that the `whoami` tool is not available | The exchange was refused | [Troubleshooting in 010](010-mcp-server-obo.md#troubleshooting) |
| The answer is not in the four-line format | The model paraphrased | The identity is the same. Read it from the destination log in step 5. |

## Cleanup

Sign out in the UI and stop the port-forward from step 1. The agent stays for the other labs.

## Next

- [011 - CLI Walkthrough](011-cli-walkthrough.md) - the same flow from the terminal
- [013 - Before and After](013-before-and-after.md) - why not a shared key or the user's own token
- [020 - Model On-Behalf-Of](020-model-obo.md)
- [030 - Egress Policy On-Behalf-Of](030-egress-policy-obo.md)
