"""Starter config written by `social-autopilot init`."""

EXAMPLE_CONFIG = """\
# social-autopilot config. Every field except brand.name and brand.niche is optional.
brand:
  name: Ledgerline
  niche: bookkeeping and cash flow for small agencies
  audience: agency owners with 5 to 30 people, founders who still do their own books
  voice:
    tone: [plain, practical, a little dry]
    do: [use real numbers, give one concrete next step, write in first person]
    avoid: [hype words, "game changer", emojis on LinkedIn]
  keywords: [cash flow, bookkeeping, agency finance, invoicing, profit margin]
  cta_url: https://example.com/newsletter

goal: grow newsletter signups from agency owners

pillars:
  - name: Money mistakes
    description: A costly finance mistake agencies make and the fix.
  - name: How to
    description: A ten minute walkthrough of one finance task.
  - name: Numbers
    description: A benchmark or metric with what good looks like.

calendar:
  start: 2026-12-07
  weeks: 2
  posts_per_week: 3
  days: [mon, wed, fri]
  time: "09:30"
  timezone: Asia/Karachi

platforms: [linkedin, x, instagram, facebook, threads, bluesky]

llm:
  provider: auto   # auto, anthropic, openai, offline
  model: null      # null uses the provider default

state_dir: .social-autopilot

analytics:
  csv: engagement.csv   # optional; used by the pipeline's analytics step
"""
