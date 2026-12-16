# AC Papers: multi-user trial

This is the dated October 2026 rollout record. The subsequent Scholar transition
and current activation prerequisites are in [Microsoft 365](SCHOLAR_MICROSOFT365.md).
Do not treat the old OpenAlex schedule below as an instruction to re-enable it.

AC Papers is installed in the **Acceleration Consortium** Slack workspace. Each
colleague has a personal DM subscription; no API key, AWS account or administrator
connection code is required. This implementation supports the installed workspace,
not a public OAuth installation flow for other workspaces.

## Member actions

1. Find **AC Papers** and open **Home**. First open registers the subscription and
   sends a welcome message to **Messages**.
2. Use **Send me a test** or `/papers test` for real-paper preview/thread cards;
   previews do not consume the formal new-paper queue.
3. `/papers status` shows last successful collection, author counts and personal
   subscription. `/papers start` can establish/resume it.
4. In the historical OpenAlex rollout, checks ran every four hours, persisted new
   papers to PAS before individual DMs, and sent a Monday personal recap.
5. `/papers pause` affects only your messages; reopening Home does not resume them.
   Resuming processes your paused backlog. New subscribers receive no pre-signup history.

The roster had 82 members: 81 confirmed/monitored, with Alan Veerman awaiting
identity information. Administrators maintain authors; members can inspect and
report relevance/matching errors. Source-indexing delays mean no four-hour
publication-to-delivery guarantee. Large queues span multiple runs. At rollout,
Scholar mail and Jev still awaited mailbox acceptance and a model key respectively.

## Implementation and recovery

Signed, workspace-checked `app_home_opened` registers members. The callback uses
the existing AWS `/slack` URL and `chat:write`, `commands`, `im:write` scopes.
See the [Slack event reference](https://docs.slack.dev/reference/events/app_home_opened/).
Each member has a DynamoDB subscription, DM and SQLite `(paper_id, user_id)` receipt.
Pauses/failures do not affect others. PAS stores each paper once; cards/recaps have
independent recipient receipts. Each run sends at most 20 new cards per person and
200 overall, with a rotating start; recap receipts are separate from that cap.
Operational alerts remain directed to the operator.

For uncertain delivery, inspect the recipient's DM first. Use the existing
production ECS bootstrap with the same state prefix and database lock:

```text
--reconcile-id 42 --recipient U0123456789 --delivered
--reconcile-recap --recipient U0123456789 --thread-ts 1720000000.000001
--reconcile-recap --recipient U0123456789 --page 0 --thread-ts 1720000000.000002
```

Use `--retry` only after confirming absence. Never upload a manually edited SQLite
file over production state. Historical acceptance: 173 tests/Ruff, three stack
updates and real collection exit 0, preserving 750 papers/receipts without historical
notifications. Actual Home callbacks, pause/resume and real-paper previews passed.
`review-evidence/subscribers-verification.json` records isolated two-subscriber
routing: two labelled TEST messages went only to the existing operator; after S3
reload, duplicates were zero. Synthetic users/papers never entered production.
A real second colleague must confirm their own first-open/welcome experience.
