# CLI Walkthrough

Sign in with the `kagent` CLI, call the agent from [010](010-mcp-server-obo.md), and follow one request through every hop: the sign-in, the exchange, and what the destination saw. Then repeat as a second user.

## Lab Objectives

- Sign in to Keycloak with `kagent auth login`, using the device authorization grant
- Call the `obo-mcp` agent as `alice`, and read who the MCP server saw
- Find the same request in the STS log, Substrate's egress gateway log, and the destination gateway log
- Sign in as `bob` and confirm the destination sees a different user
- Confirm that a request without a sign-in is refused

## Prerequisites

- [010 - MCP Server On-Behalf-Of](010-mcp-server-obo.md)
- The lab terminal from the setup labs, in `work/`, with `ALICE_PASSWORD` and `BOB_PASSWORD` set. [002](002-keycloak.md#5-get-a-token-and-read-it) shows how to read them back.
- The Keycloak port-forward and the `/etc/hosts` line from [002 step 4](002-keycloak.md#4-reach-keycloak-from-your-laptop)
- A browser on the same machine
- Local port `8083` is free

## 1. Forward the kagent API

In another terminal, leave this running:

```bash
kubectl port-forward -n kagent svc/kagent-controller 8083:8083
```

The CLI talks to `http://localhost:8083` by default, so no flag is needed.

## 2. Sign In as alice

```bash
./kagent auth login
```

The CLI asks the install for its issuer and CLI client, then starts the device grant:

```
Open http://keycloak.keycloak.svc.cluster.local:8180/realms/kagent/device and enter the code ATSI-OHUC
or open http://keycloak.keycloak.svc.cluster.local:8180/realms/kagent/device?user_code=ATSI-OHUC
Waiting for approval...
```

Open the second URL in a browser. Sign in as `alice`. Print her password in the lab terminal with `echo $ALICE_PASSWORD`. Keycloak asks whether to grant access to `kagent-cli`. Choose **Yes**. The browser shows **Device Login Successful**, and the CLI prints:

```
Logged in to http://keycloak.keycloak.svc.cluster.local:8180/realms/kagent as alice
```

Nothing in that exchange went through kagent. The CLI got its token from Keycloak directly.

Check what the CLI now sends:

```bash
./kagent auth whoami
```

```
Source:   <OS keychain, or a file>
Issuer:   http://keycloak.keycloak.svc.cluster.local:8180/realms/kagent
Subject:  ab8178aa-a5ab-4f5f-b5a0-2fd3a2f96519
User:     alice
Groups:   [finance kagent-users]
Expires:  2026-12-18T12:56:10-05:00 (valid)
```

`Subject` is the `sub` claim of alice's token. Your value differs. Keep it in a variable for step 5:

```bash
ALICE_SUB=$(./kagent auth whoami | awk '/^Subject:/ {print $2}')
echo $ALICE_SUB
```

> **The login goes to the OS keychain**, or to a file when no keychain is available. Set `KAGENT_LOGIN_FILE=<path>` before `auth login` to choose a file instead.

> **No browser, as in CI?** Set `KAGENT_ENTERPRISE_TOKEN` to an access token and skip `auth login`. With the helper from [002](002-keycloak.md#5-get-a-token-and-read-it): `export KAGENT_ENTERPRISE_TOKEN=$(kc_token alice "$ALICE_PASSWORD")`. The CLI uses that token in place of any stored login.

## 3. List the Agents

```bash
./kagent agent list
```

```
+---------+-------+----------------------+
| NAME    | READY | CREATED              |
+---------+-------+----------------------+
| obo-mcp | True  | 2026-12-18T17:08:33Z |
+---------+-------+----------------------+
```

This call already carried alice's token. The controller validated it before it answered.

## 4. Start a Conversation and Ask

A Session is one conversation with an agent:

```bash
SESSION=$(./kagent agent session create --agent obo-mcp -o json | jq -r .session.id)
echo $SESSION

./kagent agent invoke --session "$SESSION" --task "Who am I, and which agent is acting for me?"
```

The first call in a new Session can take up to a minute while the agent starts. Expected:

```
User: alice (ab8178aa-a5ab-4f5f-b5a0-2fd3a2f96519)
Acting agent: actor/kagent/session-01a28a30-b2d9-7360-9be3-e3793769cc68
Token issuer: http://enterprise-agentgateway.agentgateway-system.svc.cluster.local:7777
Token audience: http://obo-gateway.obo-demo.svc.cluster.local:8080
```

Read it line by line. This is what the MCP server received, not what the agent was told:

| Line | Meaning |
|---|---|
| `User` | The `sub` and `preferred_username` of the OBO token. It is alice, and the UUID equals `$ALICE_SUB`. |
| `Acting agent` | The OBO token's `act.sub`. It names the agent running this conversation, and ends in `session-` plus `$SESSION`. |
| `Token issuer` | The STS. The MCP server did not receive alice's Keycloak token. |
| `Token audience` | The origin of the MCP server's URL. This token is not valid anywhere else. |

The agent held none of these tokens. It called a tool and got the result back.

## 5. Follow the Request

**The STS.** One exchange, with status `200`:

```bash
kubectl logs -n agentgateway-system deploy/enterprise-agentgateway --since=10m \
  | grep '/oauth2/token' | jq -c '{time, path, status_code}'
```

```json
{"time":"2026-12-18T17:26:17.347344054Z","path":"/oauth2/token","status_code":200}
```

**Substrate's egress gateway.** It forwarded the agent's calls:

```bash
kubectl logs -n ate-system deploy/atenet-egress --since=10m \
  | grep 'http.host=obo-gateway' \
  | grep -oE 'http\.(host|path|status)=[^ ]+|ate\.actor\.name=[^ ]+' | paste - - - -
```

```
http.host=obo-gateway.obo-demo.svc.cluster.local	http.path=/mcp	http.status=200	ate.actor.name=session-01a28a30-b2d9-7360-9be3-e3793769cc68
```

`ate.actor.name` ends in the Session ID from step 4.

**The destination gateway.** It validated the OBO token and logged its claims:

```bash
kubectl logs -n obo-demo deploy/obo-gateway --since=10m \
  | grep 'jwt.user=' \
  | grep -oE 'route=[^ ]+|http\.status=[0-9]+|jwt\.(user|act)="[^"]*"' | paste - - - -
```

```
route=obo-demo/whoami	http.status=200	jwt.user="alice"	jwt.act="actor/kagent/session-01a28a30-b2d9-7360-9be3-e3793769cc68"
```

Several request lines, one exchange. An MCP tool call is a few HTTP requests: initialize, list tools, call the tool.

Compare the subject the destination logged with alice's own:

```bash
kubectl logs -n obo-demo deploy/obo-gateway --since=10m | grep -o 'jwt.sub="[^"]*"' | sort -u
echo $ALICE_SUB
```

They match.

## 6. Sign In as bob

```bash
./kagent auth logout
./kagent auth login
```

Open the URL again. If the browser still has alice's Keycloak session, use a private window. Sign in as `bob`, with the password from `echo $BOB_PASSWORD`.

Start a new conversation with the same agent:

```bash
./kagent auth whoami

SESSION=$(./kagent agent session create --agent obo-mcp -o json | jq -r .session.id)
./kagent agent invoke --session "$SESSION" --task "Who am I, and which agent is acting for me?"
```

Expected:

```
User: bob (779fbbc0-85b3-4ab9-8ca5-b035f05e9cb2)
Acting agent: actor/kagent/session-01a28a29-9a54-7456-8a4e-02ddc0c69a76
Token issuer: http://enterprise-agentgateway.agentgateway-system.svc.cluster.local:7777
Token audience: http://obo-gateway.obo-demo.svc.cluster.local:8080
```

Same agent, same MCP server, same configuration. The destination sees a different user and a different acting agent, because the conversation belongs to bob.

The destination's log now has both:

```bash
kubectl logs -n obo-demo deploy/obo-gateway --since=20m | grep -o 'jwt.user="[^"]*"' | sort | uniq -c
```

```
   4 jwt.user="alice"
   4 jwt.user="bob"
```

## 7. Call Without a Sign-In

```bash
./kagent auth logout
./kagent agent list
```

Expected:

```
Logged out
Error: list Agents: rpc error: code = Unauthenticated desc = the server requires authentication: invalid credentials; run `kagent auth login`
```

No token, no call. An OBO token cannot exist without a signed-in user at the start of the chain.

Sign in again if you continue to another lab:

```bash
./kagent auth login
```

## What You Saw

| Hop | Evidence |
|---|---|
| User → Keycloak | `kagent auth login` and the browser approval |
| User → kagent | `kagent agent list` works only with a login |
| STS | One `/oauth2/token` line with status `200` |
| Substrate's egress gateway | The outbound request, tagged with the conversation's Session ID |
| Destination | `jwt.user` is the signed-in user, `jwt.act` names the agent running the conversation |

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `auth login` fails before it prints a URL | The controller port-forward is not running, or the issuer name does not resolve | Check step 1, and the `/etc/hosts` line from [002 step 4](002-keycloak.md#4-reach-keycloak-from-your-laptop) |
| The browser cannot open the device URL | The Keycloak port-forward stopped | Restart it: `kubectl port-forward -n keycloak svc/keycloak 8180:8180` |
| The browser signs in as the previous user without asking | Keycloak still has that browser session | Use a private window |
| `Error: unknown command "auth" for "kagent"` | The open source `kagent` on your `PATH` ran, not the enterprise CLI | Use `./kagent` from `work/` |
| `agent invoke` prints that the `whoami` tool is not available | The exchange was refused | [Troubleshooting in 010](010-mcp-server-obo.md#troubleshooting) |
| The answer is correct but in another format | The model did not follow the four-line format | The tool output is the same. Read the destination log in step 5. |
| A tool call in an older conversation is refused | The user's token expired. Tokens last 30 minutes in this realm. | Sign in again, then send another message in that conversation |

## Cleanup

Delete the stored login. The agent stays for the other labs:

```bash
./kagent auth logout
unset ALICE_SUB SESSION
```

Stop the port-forward from step 1 when you are done with the CLI.

## Next

- [012 - UI Walkthrough](012-ui-walkthrough.md) - the same flow in the browser
- [013 - Before and After](013-before-and-after.md) - why not a shared key or the user's own token
- [014 - Authorize on the Exchanged Token](014-authorize-on-identity.md)
- [020 - Model On-Behalf-Of](020-model-obo.md)
- [030 - Egress Policy On-Behalf-Of](030-egress-policy-obo.md)
