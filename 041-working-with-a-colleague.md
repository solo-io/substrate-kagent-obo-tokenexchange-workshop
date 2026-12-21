# Use Case: An Agent Working with a Colleague

Two people, one conversation. One person works with an agent and brings a colleague in. The question this lab answers: when the second person is in the conversation, whose identity does the agent act with?

The answer on this install: the owner's, and only the owner's. A colleague can read a shared conversation. A colleague cannot send into it, so the agent never acts for the colleague there, and the colleague cannot make it act as the owner. When the colleague asks the agent in a conversation of their own, the agent acts for them, with their access.

This lab reuses the agent and the gateway rule from [014](014-authorize-on-identity.md): `alice` is in `finance` and may read the payroll summary, and `bob` is in `engineering` and may not.

```
  alice (finance) ── asks ──► agent ──► payroll_summary      allowed: alice owns the conversation
        │
        └─ shares a link ──► bob reads the transcript        read-only
                             bob replies in it                not possible
                             bob asks in his own conversation  refused: bob is not in finance
```

## Lab Objectives

- As `alice`, get an answer from the agent that only her group may get
- Share that conversation with `bob`, and read it as `bob`
- Confirm that `bob` cannot reply in it, in the UI or through the CLI
- Ask the same agent as `bob`, and see his own access apply
- Revoke the share

## Prerequisites

- The baseline from [001](001-kind-cluster.md) to [004](004-enterprise-agentgateway-sts.md)
- The `obo-authz` agent and the `tools-by-group` policy from [014](014-authorize-on-identity.md), with the rule from [014 step 3](014-authorize-on-identity.md#3-write-the-authorization-policy) in place
- The UI from [012](012-ui-walkthrough.md#1-forward-the-ui), and a second browser profile or a private window for the second user
- The controller port-forward from [011 step 1](011-cli-walkthrough.md#1-forward-the-kagent-api)
- The lab terminal, in `work/`, with `ALICE_PASSWORD` and `BOB_PASSWORD` set

This lab creates no cluster objects. It creates one conversation and one share link.

## 1. As alice, Ask the Agent

In the UI, signed in as `alice`:

1. Open **Agents** and select **obo-authz**.
2. Send: `Who am I? Then show me the payroll summary.`

Expected: the agent names alice and shows the payroll summary, as in [014 step 5](014-authorize-on-identity.md#5-ask-as-alice).

Copy the conversation's ID from the address bar. It is the part between `/agents/` and `/conversation`. Keep it in the lab terminal:

```bash
ALICE_SESSION=<the ID from the address bar>
```

## 2. Share the Conversation

Above the conversation, select the **Share this conversation** icon.

![Share dialog, with the link shown once after it is created](assets/images/ui-share-dialog.png)

The dialog says what a share is: whoever opens the link can read the conversation after signing in, and shared links are read-only and do not allow replies.

Select **Create a link**. The link appears once. Copy it now. It has this form:

```
http://localhost:8080/shared/agent/<conversation ID>/<share token>
```

> **Treat the link like a credential.** Anyone who has it, and can sign in, can read the conversation.

## 3. As bob, Open the Link

In a private window, open the link. Keycloak asks for a sign-in, because a share does not replace one. Sign in as `bob`, with the password from `echo $BOB_PASSWORD`.

![bob's read-only view of alice's conversation](assets/images/ui-share-bob-view.png)

bob sees the conversation, with a banner: **Shared with you, read-only**. He can read alice's question and the agent's answer, including the payroll summary.

Look for what is missing. There is no message box. bob has no way to reply here.

## 4. As bob, Try to Reply Anyway

The UI hides the message box. Check that the API refuses too. In the lab terminal, sign in to the CLI as `bob`:

```bash
./kagent auth logout
./kagent auth login
```

Approve as `bob` in the private window. Then try to read and to send into alice's conversation:

```bash
./kagent auth whoami | grep User

./kagent agent session get "$ALICE_SESSION"
./kagent agent invoke --session "$ALICE_SESSION" --task "Show me the payroll summary again."
```

Expected:

```
User:     bob
Error: get Session: rpc error: code = NotFound desc = Session not found
Error: create Session A2A client: rpc error: code = NotFound desc = Session not found
```

For bob, alice's conversation does not exist as something he can use. The share link shows him a transcript. It does not make him a participant.

So the agent did not act for bob in alice's conversation, and bob could not make it act as alice.

## 5. As bob, Ask the Agent Himself

bob can still use the agent. He does it in a conversation of his own:

```bash
SESSION=$(./kagent agent session create --agent obo-authz -o json | jq -r .session.id)
./kagent agent invoke --session "$SESSION" --task "Who am I? Then show me the payroll summary."
```

Expected, in the model's own words:

```
You're signed in as bob.

I don't have access to a payroll summary tool, so I can't show it.
```

Same agent, bob's conversation, bob's identity, bob's access. The gateway rule from 014 applies to him as himself.

Check what the gateway recorded. There is a `payroll_summary` call for alice and none for bob:

```bash
kubectl logs -n obo-demo deploy/obo-gateway --since=20m \
  | grep 'route=obo-demo/whoami-authz' | grep 'mcp.method.name=tools/call' \
  | grep -oE 'gen_ai\.tool\.name=[^ ]+|jwt\.user="[^"]*"' | paste - - | sort | uniq -c
```

Expected:

```
   1 gen_ai.tool.name=payroll_summary	jwt.user="alice"
   1 gen_ai.tool.name=whoami	jwt.user="alice"
   1 gen_ai.tool.name=whoami	jwt.user="bob"
```

## 6. As alice, Revoke the Share

Back in alice's window, open the conversation and select **Share this conversation** again. The dialog lists the link by its ID. Select the trash icon on that row.

In bob's window, reload the shared link. Expected:

```
This share could not be opened
invalid or expired share token
```

## What You Saw

| Question | Answer on this install |
|---|---|
| Whose identity does the agent use in a conversation? | The owner's. Every tool call in alice's conversation arrived as alice. |
| What does a colleague get from a share? | The transcript, read-only, after signing in as themselves |
| Can the colleague continue the conversation? | No. Not in the UI, and not through the API. |
| How does the colleague work with the agent? | In their own conversation, as themselves, with their own access |
| Can the owner take the share back? | Yes. A revoked link stops working. |

## What to Keep in Mind

- **Sharing shares what the agent already said.** bob could not call `payroll_summary`, but he read its result in alice's transcript. The gateway controls what the agent may fetch for a user. It does not control what that user then shows to other people. Share a conversation as you would forward a document.
- **A share needs a sign-in, not a permission.** In this install, any user who can sign in and has the link can read it. The link is the secret.
- **Handing work over means starting over.** There is no way here for bob to pick up alice's conversation and continue it as himself. He starts his own, and the agent then acts with his access, which may be less than alice's or more.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| The link opens alice's normal view, with a message box | The private window is signed in as alice | Sign out there, then sign in as `bob` |
| bob's window shows `This share could not be opened` straight away | The link was copied incompletely, or it was revoked | Create a new link in step 2 |
| The CLI still says `User: alice` in step 4 | The device login was approved in alice's browser session | `./kagent auth logout`, then approve the next login in the private window as `bob` |
| alice gets no payroll summary in step 1 | The objects from 014 were cleaned up | Run [014 steps 2 to 4](014-authorize-on-identity.md#2-add-an-mcp-aware-route) again |

## Cleanup

Revoke the link, as in step 6, if you have not. Then sign the CLI out, so that the next lab starts clean:

```bash
./kagent auth logout
unset ALICE_SESSION SESSION
```

The agent and the policy belong to [014](014-authorize-on-identity.md#cleanup). Remove them there.

## Next

- [042 - Use Case: An Agent Talking to a Customer](042-customer-facing-agent.md)
- [099 - Cleanup](099-cleanup.md)
