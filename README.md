<p align="center">
  <img src="assets/banner.svg" alt="social-autopilot banner" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Protector47/social-autopilot/actions/workflows/ci.yml"><img src="https://github.com/Protector47/social-autopilot/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-blue.svg" alt="Python 3.10+">
</p>

# social-autopilot

A command line tool that plans a content calendar, writes posts for six
platforms, keeps every draft in a review queue, and publishes only what a
human approved. It runs on your own API keys, works fully offline without
them, and keeps all state in plain JSON files you can read and commit.

## The problem

Posting consistently on several networks is mostly repetitive work: deciding
what to say each week, rewriting the same idea to fit 280 characters on X and
3,000 on LinkedIn, picking hashtags, and remembering to post. Hosted
schedulers solve this with a web app, a subscription, and your account tokens
on someone else's server. Fully autonomous "AI agents" go further and post
without anyone reading the text first, which is how brands end up apologizing
for a bot.

social-autopilot takes a narrower position:

- **You own the keys and the data.** Bring an Anthropic or OpenAI key (or any
  OpenAI compatible server, such as a local Ollama). Tokens stay in your
  environment. State is a folder of JSON files.
- **A human approves every post.** Drafts never leave the queue without an
  explicit `approve`, publishing is a dry run unless you pass `--live`, and an
  edit after approval revokes that approval.
- **It works with no keys at all.** Deterministic templates produce a usable
  calendar, drafts, and hashtag sets offline. Tests run the same way.
- **It is small.** Two runtime dependencies (PyYAML and requests), one CLI,
  easy to read in an afternoon and to wire into cron or CI.

If you want a full scheduling platform with a UI, team seats, and 20+
integrations, use [Postiz](https://github.com/gitroomhq/postiz-app). This
project is for people who prefer a scriptable tool they can audit.

## Features

| Area | What it does |
| --- | --- |
| Content calendar | Turns a brand and goal YAML into a multi week plan: dates, times, time zone, pillar, format, topic, and angle per slot. |
| Multi platform rewriter | One idea becomes LinkedIn, X, Instagram, Facebook, Threads, and Bluesky variants, each fitted to that platform's length and hashtag rules. |
| Hook and caption packs | Five hooks in different styles, two captions, calls to action matched to your goal, and ranked hashtags built from your keywords. |
| Approval queue | Every draft starts as `draft`. Only `approved` items can publish, and approval is tied to a hash of the exact text. |
| Publishing | Built in adapters for X (API v2) and LinkedIn (UGC Posts API) using your own OAuth tokens. Other platforms are clearly marked stubs with export. |
| Analytics | Reads an engagement CSV from any network or scheduler and reports rates by platform, pillar, format, weekday, and hour, plus next post suggestions. |
| Pipeline | One command runs everything from one config. Progress is saved after each post idea, so an interrupted run resumes where it stopped. |

## Architecture

```mermaid
flowchart LR
    cfg[Config YAML<br/>brand, goal, pillars,<br/>calendar, platforms] --> cal[Calendar]
    llm[(LLM provider<br/>Anthropic, OpenAI,<br/>or offline templates)] -.-> cal
    llm -.-> pack
    llm -.-> rw
    cal --> pack[Hook, caption,<br/>CTA, hashtag pack]
    pack --> rw[Rewriter and<br/>platform fitter]
    rw --> q[(Draft queue<br/>queue.json)]
    human{{Human review<br/>approve, edit, reject}} --> q
    q -->|approved and due| pub[Publisher]
    pub -->|dry run default| log[Console preview]
    pub -->|--live| api[X API v2<br/>LinkedIn UGC]
    csv[Engagement CSV] --> ana[Analytics]
    llm -.-> ana
    ana --> sug[Report and<br/>next post ideas]
```

Every model call asks for JSON and is validated before use. If the call
fails, times out, or returns something malformed, that step quietly falls
back to the offline templates, so a flaky API never kills a long run. All
generated text, from a model or a template, passes through the same fitter
that enforces character limits and hashtag caps.

## Install

Requires Python 3.10 or newer.

```bash
git clone https://github.com/Protector47/social-autopilot.git
cd social-autopilot
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e .
```

For development, install the extras with `pip install -e ".[dev]"`.

## Quick start

```bash
social-autopilot init            # writes social-autopilot.yaml
# edit the brand section, then:
social-autopilot pipeline        # calendar + drafts for every platform
social-autopilot queue list      # review
social-autopilot approve 09b9fce1 497a8adf
social-autopilot publish         # dry run: shows exactly what would post
social-autopilot publish --live  # sends approved posts that are due
```

Without any API key this runs on the offline templates. Set
`ANTHROPIC_API_KEY` or `OPENAI_API_KEY` to have a model write the copy.

## Usage

### Commands

| Command | Purpose |
| --- | --- |
| `init [path]` | Write a starter config. |
| `platforms` | Show the rules enforced for each platform and which have adapters. |
| `calendar [--json] [--out file]` | Print the content calendar as a markdown table or JSON. |
| `pack "topic" [--angle] [--json]` | Hooks, captions, CTAs, and hashtags for one topic. |
| `rewrite "idea" [--angle] [--platforms x,linkedin] [--json]` | One idea, one variant per platform. |
| `pipeline [--live] [--restart] [--stop-after step] [--ignore-schedule]` | Run calendar, drafts, publish, and analytics. |
| `queue list [--status] [--platform]` | List drafts. |
| `queue show <id>` | Full JSON for one draft. |
| `queue export [--status approved] [--out file.md]` | Export drafts as markdown, for platforms without an adapter. |
| `approve <id>... \| --all [--platform]` | Approve drafts. |
| `reject <id>...` | Reject drafts. |
| `edit <id> --text "..." \| --file post.txt` | Replace the text. This revokes any approval. |
| `publish [--live] [--platform] [--ignore-schedule] [--limit N]` | Publish approved, due drafts. Dry run by default. |
| `analyze file.csv [--out report.md] [--json] [--top N]` | Engagement summary and suggestions. |

Global options go before the command: `-c/--config`, `--provider
{auto,anthropic,openai,offline}`, `--state-dir`, `-v`.

Draft ids accept any unique prefix, so `approve 09b9` works.

### Example: one idea, three platforms

```text
$ social-autopilot rewrite "Why agencies run out of cash in profitable months" \
    --angle "late invoices, not low margins" --platforms linkedin,x,threads

=== linkedin (277/3000, offline) ===
Why agencies run out of cash in profitable months. The mistake is usually simpler than people think.

The short version: late invoices, not low margins.

Pick one thing to change this week and measure it.

What is your take? Reply below.

#CashFlow #AgencyFinance #ProfitMargin

=== x (196/280, offline) ===
Why agencies run out of cash in profitable months: 3 things to check first. The short version: late invoices, not low margins. Full breakdown here: https://example.com/newsletter #CashFlow #AgencyFinance

=== threads (176/500, offline) ===
Why agencies run out of cash in profitable months. The usual fix makes it worse.

The short version: late invoices, not low margins.

What is your take? Reply below.

#CashFlow
```

That is the offline output. Treat it as a structured first draft: the hook,
angle, CTA, and hashtags are in place and the lengths are right, and a person
or a model fills in the specifics. With an API key the same command returns
model written copy that goes through the same fitter.

### Config

`social-autopilot init` writes a commented example
([examples/social-autopilot.yaml](examples/social-autopilot.yaml)). Only
`brand.name` and `brand.niche` are required.

| Key | Default | Notes |
| --- | --- | --- |
| `brand.name`, `brand.niche` | required | Used in every prompt and template. |
| `brand.audience` | empty | The first phrase before a comma or "with" is used inside sentences. |
| `brand.voice.tone`, `do`, `avoid` | clear, practical | Passed to the model as voice rules. |
| `brand.keywords` | empty | Drive topics offline and rank hashtags. |
| `brand.cta_url` | empty | Used in link CTAs. Instagram gets "link in bio" instead. |
| `goal` | grow an audience | A goal mentioning signups, leads, sales, or traffic puts link CTAs first. |
| `pillars` | four generic pillars | Assigned to slots round robin. |
| `calendar.start` | next Monday | No post is scheduled before this date. |
| `calendar.weeks` | 4 | 1 to 26. |
| `calendar.posts_per_week` | number of days | Extra posts land on the same days three hours later. |
| `calendar.days`, `time`, `timezone` | mon, wed, fri, 09:00, UTC | Any IANA time zone. |
| `platforms` | all six | `twitter` is accepted as an alias for `x`. |
| `llm.provider`, `llm.model` | auto, provider default | `auto` uses Anthropic, then OpenAI, then offline. |
| `state_dir` | `.social-autopilot` | Relative to the config file. |
| `analytics.csv` | none | When set and present, the pipeline writes `analytics.md`. |

### Platform rules

| Platform | Max characters | Max hashtags | Adapter |
| --- | --- | --- | --- |
| LinkedIn | 3000 | 3 | yes |
| X | 280 (links count as 23) | 2 | yes |
| Instagram | 2200 | 5 | stub |
| Facebook | 2000 | 2 | stub |
| Threads | 500 | 1 | stub |
| Bluesky | 300 | 2 | stub |

When a variant is too long, the fitter drops body sentences from the end
first, keeps the hook and the call to action, then drops hashtags, and only
then truncates at a word boundary. Each draft records what was changed in its
`warnings` field.

## Approval and safety model

1. Generated posts enter the queue as `draft`. Re-running the pipeline never
   overwrites an existing item, so your edits and approvals survive.
2. `approve` stores a SHA-256 hash of the exact text. `edit` resets the item to
   `draft`. If the text changes any other way, the publisher sees the hash
   mismatch and skips it.
3. `publish` without `--live` prints what would be sent and changes nothing.
4. With `--live`, only items that are approved, unchanged since approval,
   within the platform limit, and past their scheduled time are sent, up to
   `--limit` per run (default 10).
5. Missing credentials or a stub platform skip the item and leave it
   approved. An API rejection marks it `failed` with the error, and it needs a
   fresh approval to retry.
6. Error messages are built from the API response body. Tokens are never
   included in output or state files.

## API keys and OAuth

All credentials come from environment variables. See
[.env.example](.env.example). Nothing is read from or written to disk by the
tool itself.

### LLM providers

| Variable | Purpose |
| --- | --- |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | Claude via the Messages API. |
| `OPENAI_API_KEY`, `OPENAI_MODEL`, `OPENAI_BASE_URL` | OpenAI chat completions, or any compatible server. For Ollama use `OPENAI_BASE_URL=http://localhost:11434/v1` and any non empty key. |

### X (Twitter)

Posting requires an **OAuth 2.0 user context** access token. App only bearer
tokens cannot create posts.

1. In the [X developer portal](https://developer.x.com/), create a project and
   app, enable OAuth 2.0 user authentication, and set a callback URL.
2. Run the Authorization Code with PKCE flow with the scopes `tweet.read
   tweet.write users.read` (add `offline.access` if you want a refresh token).
3. Export the access token as `X_USER_ACCESS_TOKEN`.

Access tokens from this flow expire after about two hours. For unattended runs,
refresh it with your refresh token before calling `publish --live`. Check your
API tier's posting limits; the free tier is very low.

### LinkedIn

1. Create an app at [LinkedIn Developers](https://www.linkedin.com/developers/)
   and add the "Share on LinkedIn" and "Sign In with LinkedIn using OpenID
   Connect" products.
2. Run the 3-legged OAuth flow with the scopes `w_member_social openid
   profile`.
3. Export the token as `LINKEDIN_ACCESS_TOKEN`.
4. Get your member id from the `sub` field of `GET
   https://api.linkedin.com/v2/userinfo` and export
   `LINKEDIN_AUTHOR_URN=urn:li:person:<sub>`.

To post as a company page, use `urn:li:organization:<id>`, request
`w_organization_social`, and be an admin of the page. Member tokens last 60
days.

This adapter uses the UGC Posts endpoint (`/v2/ugcPosts`), which still works
for text posts. LinkedIn recommends the newer versioned Posts API for new
integrations; moving to it is on the roadmap.

### Platforms without an adapter

Instagram, Facebook, Threads, and Bluesky are stubs. Publishing to them fails
with a message describing what the real integration needs, and the item stays
approved. Export the approved posts and paste or schedule them elsewhere:

```bash
social-autopilot queue export --status approved --out approved.md
```

## Analytics

Export post level data from LinkedIn, X, Meta Business Suite, or your
scheduler into a CSV. Column names are matched case insensitively against
common aliases:

| Field | Accepted column names |
| --- | --- |
| platform (required) | platform, network, channel |
| impressions (required) | impressions, views, reach |
| engagement | likes or reactions, comments or replies, shares or reposts, saves or bookmarks, clicks |
| optional | date or published_at, topic or text, pillar or category, format or type, post_id |

```bash
social-autopilot analyze examples/engagement.csv --out report.md
```

Engagement rate is total engagements divided by impressions. Groups with fewer
than two posts are left out of the suggestions so one lucky post does not drive
the plan. With an API key, the model adds three concrete next post ideas on top
of the rule based suggestions. See
[examples/sample-analytics.md](examples/sample-analytics.md) for the full
report from the bundled sample data.

## Pipeline and state

```bash
social-autopilot pipeline                 # calendar, drafts, publish (dry run), analytics
social-autopilot pipeline --stop-after drafts
social-autopilot pipeline --live          # after approving, publish what is due
```

State lives in `state_dir` (default `.social-autopilot/`, git ignored):

| File | Contents |
| --- | --- |
| `pipeline.json` | Config fingerprint and completed steps and entries. |
| `calendar.json`, `calendar.md` | The plan. |
| `packs/<entry>.json` | Hook, caption, CTA, and hashtag pack per entry. |
| `queue.json` | Every draft with status, schedule, approval hash, and remote URL. |
| `analytics.md` | The latest engagement report. |

Progress is saved after every calendar entry, so a crash or Ctrl+C loses at
most one entry. If the config changes, the pipeline refuses to mix two plans
and asks for `--restart`, which rebuilds the calendar, drops unapproved drafts
from the old plan, and keeps approved and published ones.

A typical cron setup runs the planning step weekly and the publish step every
15 minutes:

```cron
0 8 * * 1     cd /srv/brand && social-autopilot pipeline --stop-after drafts
*/15 * * * *  cd /srv/brand && social-autopilot publish --live
```

## Project layout

```text
src/social_autopilot/
  cli.py            argument parsing and commands
  config.py         YAML loading and validation
  llm.py            Anthropic, OpenAI compatible, and offline providers
  calendar.py       slot scheduling and idea generation
  packs.py          hooks, captions, CTAs, hashtag ranking
  rewriter.py       per platform variants and the length fitter
  platforms.py      platform rules
  queue.py          draft queue and approval gate
  publish.py        publish orchestration and safety checks
  publishers/       X, LinkedIn, and stub adapters
  analytics.py      CSV parsing, grouping, suggestions
  pipeline.py       resumable end to end run
tests/              offline test suite (no network, mocked APIs and models)
examples/           sample config, engagement CSV, and report
```

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest
python scripts/check_dashes.py
```

Tests never touch the network: a fixture blocks outgoing requests and clears
credential variables, model calls go through a fake provider, and HTTP calls
go through a fake session. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Limitations and roadmap

- Text posts only. Images and video for Instagram, Threads, and LinkedIn are
  not handled yet.
- No built in OAuth helper. You bring a valid token.
- Planned: Bluesky adapter (AT Protocol app passwords), LinkedIn versioned
  Posts API, Threads API adapter, image attachments, and a token refresh hook
  for X.

## License

[MIT](LICENSE). Copyright (c) 2026 Protector47.

---

Maintained by [Protector47](https://github.com/Protector47) · https://www.protector47.com/
