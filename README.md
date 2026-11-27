# Telegram business bots: three working demos

Small, dependency-free Python projects showing the kind of work I do for small
businesses. Everything uses only the Python 3.10+ standard library, so there is
nothing to install except Python itself (tests need `pytest`).

| Project | What it does |
|---|---|
| `greeter_bot/` | Greets a client, asks what they need, collects name, contact and a short brief, then forwards the request to the team's private chat and saves it to `leads.jsonl`. |
| `faq_bot/` | AI support bot. Finds the relevant FAQ entries (BM25 search), asks an LLM to answer **only** from them, and hands unknown questions to a human instead of guessing. Works without an API key too (returns the best FAQ entry). |
| `crm_digest/` | Reads a CRM CSV export and builds a weekly summary: new / won / lost deals, win rate, open pipeline by stage, deals that went quiet. Optional AI comment; can post to Telegram. |

`common/` holds a small Telegram Bot API client and an LLM client (Anthropic and
OpenAI) so the demos share one tested HTTP layer.

## Quick start

```bash
python3 -m pytest -q                      # 41 tests, no network needed

# Greeter bot
export BOT_TOKEN=...                      # create a bot with @BotFather
export TEAM_CHAT_ID=...                   # add the bot to your team chat, send /id there
python3 -m greeter_bot.bot

# FAQ bot (edit faq_bot/knowledge.md for your own business)
export ANTHROPIC_API_KEY=...              # optional
python3 -m faq_bot.bot

# CRM digest
python3 -m crm_digest.digest crm_digest/deals_sample.csv --today 2026-11-27
python3 -m crm_digest.digest your_export.csv --ai --send
```

See `.env.example` for all settings.

## Design notes

- **Logic is separated from Telegram I/O.** Conversation flow, retrieval and
  digest maths are plain functions, tested with fake APIs, so they are easy to
  change safely.
- **The AI never does the maths or invents answers.** The CRM numbers are
  computed in code; the model only comments on them. The FAQ bot passes the
  model only retrieved entries and falls back to a human when nothing matches.
- **User text is escaped** before it goes into HTML messages for the team chat.
- **Failure handling:** one bad update never stops the polling loop; a model
  outage degrades to the plain FAQ answer or the plain digest.

## Honest limitations

- Sessions in the greeter bot are kept in memory (a restart loses unfinished
  conversations). For production, store them in SQLite or Redis.
- The bots use long polling. For high traffic, switch to webhooks.
- The tests use fake HTTP clients, so they run offline. The bots have not yet
  been exercised against the live Telegram and LLM servers: do a first manual
  run with your own bot token and API key.
- The FAQ text and CRM data are **fictional sample content.**
