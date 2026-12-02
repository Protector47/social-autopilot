"""Command line interface."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from social_autopilot import __version__
from social_autopilot.analytics import AnalyticsError, analyze, report_markdown
from social_autopilot.calendar import build_calendar, calendar_markdown
from social_autopilot.config import ConfigError, load_config
from social_autopilot.llm import LLMError, get_provider
from social_autopilot.packs import build_pack
from social_autopilot.pipeline import STEPS, PipelineError, run_pipeline
from social_autopilot.platforms import PLATFORMS, normalize_platforms
from social_autopilot.publish import publish_approved
from social_autopilot.queue import STATUSES, DraftQueue, QueueError
from social_autopilot.rewriter import Idea, rewrite_idea
from social_autopilot.templates import EXAMPLE_CONFIG
from social_autopilot.utils import write_json

DEFAULT_CONFIG = "social-autopilot.yaml"
DEFAULT_STATE = Path(".social-autopilot")


class CLIError(RuntimeError):
    pass


def _print(text: str = "") -> None:
    print(text)


def _llm(args, config=None):
    name = args.provider or (config.llm_provider if config else "auto")
    model = config.llm_model if config else None
    try:
        return get_provider(name, model=model)
    except LLMError as exc:
        raise CLIError(str(exc)) from exc


def _config(args):
    return load_config(args.config)


def _state_dir(args) -> Path:
    if getattr(args, "state_dir", None):
        return Path(args.state_dir)
    path = Path(args.config)
    if path.exists():
        return load_config(path).state_dir
    return DEFAULT_STATE


def _queue(args) -> DraftQueue:
    return DraftQueue(_state_dir(args) / "queue.json")


def cmd_init(args) -> int:
    path = Path(args.path)
    if path.exists() and not args.force:
        raise CLIError(f"{path} already exists (use --force to overwrite)")
    path.write_text(EXAMPLE_CONFIG, encoding="utf-8")
    _print(f"Wrote {path}. Edit the brand section, then run: social-autopilot pipeline")
    return 0


def cmd_platforms(args) -> int:
    for rules in PLATFORMS.values():
        status = "adapter" if rules.publishable else "stub"
        _print(f"{rules.name:10} {status:8} {rules.describe()}")
    return 0


def cmd_calendar(args) -> int:
    config = _config(args)
    entries = build_calendar(config, llm=_llm(args, config))
    if args.json:
        _print(json.dumps([e.to_dict() for e in entries], indent=2))
    else:
        _print(calendar_markdown(entries, f"{config.brand.name} content calendar"))
    if args.out:
        write_json(args.out, [e.to_dict() for e in entries])
    return 0


def cmd_pack(args) -> int:
    config = _config(args)
    pack = build_pack(
        config.brand, args.topic, angle=args.angle or "", goal=config.goal, llm=_llm(args, config)
    )
    if args.json:
        _print(json.dumps(pack.to_dict(), indent=2))
        return 0
    _print(f"Topic: {pack.topic}  (source: {pack.source})\n\nHooks:")
    _print("\n".join(f"  - {h}" for h in pack.hooks))
    _print("\nCaptions:")
    _print("\n".join(f"  - {c}" for c in pack.captions))
    _print("\nCalls to action:")
    _print("\n".join(f"  - {c}" for c in pack.ctas))
    _print(f"\nHashtags: {' '.join(pack.hashtags)}")
    return 0


def cmd_rewrite(args) -> int:
    config = _config(args)
    platforms = config.platforms
    if args.platforms:
        platforms = normalize_platforms([p for p in args.platforms.split(",") if p.strip()])
    idea = Idea(topic=args.idea, angle=args.angle or "")
    variants = rewrite_idea(config.brand, idea, platforms, goal=config.goal, llm=_llm(args, config))
    if args.json:
        _print(json.dumps([v.to_dict() for v in variants], indent=2))
        return 0
    for v in variants:
        _print(f"=== {v.platform} ({v.char_count}/{v.limit}, {v.source}) ===")
        _print(v.text)
        for w in v.warnings:
            _print(f"  note: {w}")
        _print()
    return 0


def cmd_queue(args) -> int:
    queue = _queue(args)
    if args.action == "list":
        drafts = queue.filter(status=args.status, platform=args.platform)
        if not drafts:
            _print("Queue is empty for that filter.")
            return 0
        for d in drafts:
            first = d.text.splitlines()[0][:70] if d.text else ""
            when = f"{d.scheduled_date} {d.scheduled_time}"
            _print(f"{d.id}  {d.status:9} {d.platform:9} {when}  {first}")
        counts = ", ".join(f"{k}={v}" for k, v in queue.counts().items() if v)
        _print(f"\n{len(drafts)} shown. Totals: {counts}")
        return 0
    if args.action == "show":
        if not args.id:
            raise CLIError("queue show needs a draft id")
        d = queue.get(args.id)
        _print(json.dumps(d.to_dict(), indent=2, ensure_ascii=False))
        return 0
    if args.action == "export":
        status = args.status or "approved"
        drafts = queue.filter(status=status, platform=args.platform)
        lines = [f"# {status.capitalize()} drafts", ""]
        for d in drafts:
            lines += [
                f"## {d.platform} | {d.scheduled_date} {d.scheduled_time} {d.timezone} | {d.id}",
                "",
                "```text",
                d.text,
                "```",
                "",
            ]
        text = "\n".join(lines)
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
            _print(f"Exported {len(drafts)} drafts to {args.out}")
        else:
            _print(text)
        return 0
    raise CLIError(f"unknown queue action {args.action}")


def cmd_approve(args) -> int:
    queue = _queue(args)
    if args.all:
        targets = [d.id for d in queue.filter(status="draft", platform=args.platform)]
    else:
        targets = args.ids
    if not targets:
        raise CLIError("nothing to approve: pass draft ids or --all")
    for draft_id in targets:
        d = queue.approve(draft_id)
        _print(f"approved {d.id} ({d.platform}, {d.scheduled_date})")
    queue.save()
    return 0


def cmd_reject(args) -> int:
    queue = _queue(args)
    for draft_id in args.ids:
        d = queue.reject(draft_id)
        _print(f"rejected {d.id} ({d.platform})")
    queue.save()
    return 0


def cmd_edit(args) -> int:
    queue = _queue(args)
    if args.file:
        text = Path(args.file).read_text(encoding="utf-8")
    elif args.text is not None:
        text = args.text
    else:
        raise CLIError("pass --text or --file")
    d = queue.edit(args.id, text)
    queue.save()
    _print(f"updated {d.id}; status reset to draft, approve it again before publishing")
    return 0


def _print_outcomes(outcomes, live: bool) -> None:
    if not outcomes:
        _print("No approved drafts. Approve with: social-autopilot approve <id>")
        return
    for o in outcomes:
        if o.action == "would_publish":
            _print(f"[dry run] {o.draft_id} -> {o.platform}:\n{o.detail}\n")
        else:
            _print(f"{o.action:9} {o.draft_id} {o.platform}: {o.detail}")
    if not live:
        _print("Dry run only. Nothing was sent. Add --live to publish.")


def cmd_publish(args) -> int:
    queue = _queue(args)
    outcomes = publish_approved(
        queue,
        live=args.live,
        platform=args.platform,
        ignore_schedule=args.ignore_schedule,
        limit=args.limit,
    )
    _print_outcomes(outcomes, args.live)
    return 1 if any(o.action == "failed" for o in outcomes) else 0


def cmd_analyze(args) -> int:
    config = load_config(args.config) if Path(args.config).exists() else None
    report = analyze(args.csv, llm=_llm(args, config), top_n=args.top)
    if args.json:
        _print(json.dumps(report.to_dict(), indent=2))
    else:
        text = report_markdown(report)
        _print(text)
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
    return 0


def cmd_pipeline(args) -> int:
    config = _config(args)
    result = run_pipeline(
        config,
        llm=_llm(args, config),
        live=args.live,
        restart=args.restart,
        stop_after=args.stop_after,
        ignore_schedule=args.ignore_schedule,
        on_progress=_print,
    )
    if result.publish:
        _print()
        _print_outcomes(result.publish, args.live)
    counts = ", ".join(f"{k}={v}" for k, v in result.queue_counts.items() if v)
    if counts:
        _print(f"Queue: {counts}")
    if result.queue_counts.get("draft"):
        _print("Review drafts with `social-autopilot queue list`, then approve the ones to post.")
    return 1 if any(o.action == "failed" for o in result.publish) else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="social-autopilot",
        description="Plan, write, review, and publish social posts with your own API keys.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("-c", "--config", default=DEFAULT_CONFIG, help="YAML config path")
    parser.add_argument(
        "--provider",
        choices=("auto", "anthropic", "openai", "offline"),
        help="override the LLM provider from the config",
    )
    parser.add_argument("--state-dir", help="override the state directory")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="write a starter config")
    p.add_argument("path", nargs="?", default=DEFAULT_CONFIG)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("platforms", help="show per-platform rules")
    p.set_defaults(func=cmd_platforms)

    p = sub.add_parser("calendar", help="generate a content calendar")
    p.add_argument("--json", action="store_true")
    p.add_argument("--out", help="also write the calendar as JSON to this path")
    p.set_defaults(func=cmd_calendar)

    p = sub.add_parser("pack", help="hooks, captions, CTAs, and hashtags for a topic")
    p.add_argument("topic")
    p.add_argument("--angle")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_pack)

    p = sub.add_parser("rewrite", help="rewrite one idea for each platform")
    p.add_argument("idea")
    p.add_argument("--angle")
    p.add_argument("--platforms", help="comma separated, default from config")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_rewrite)

    p = sub.add_parser("queue", help="list, show, or export drafts")
    p.add_argument("action", choices=("list", "show", "export"))
    p.add_argument("id", nargs="?")
    p.add_argument("--status", choices=STATUSES)
    p.add_argument("--platform", choices=tuple(PLATFORMS))
    p.add_argument("--out", help="export destination (markdown)")
    p.set_defaults(func=cmd_queue)

    p = sub.add_parser("approve", help="approve drafts for publishing")
    p.add_argument("ids", nargs="*")
    p.add_argument(
        "--all", action="store_true", help="approve every draft (optionally per platform)"
    )
    p.add_argument("--platform", choices=tuple(PLATFORMS))
    p.set_defaults(func=cmd_approve)

    p = sub.add_parser("reject", help="reject drafts")
    p.add_argument("ids", nargs="+")
    p.set_defaults(func=cmd_reject)

    p = sub.add_parser("edit", help="replace a draft's text (revokes approval)")
    p.add_argument("id")
    p.add_argument("--text")
    p.add_argument("--file")
    p.set_defaults(func=cmd_edit)

    p = sub.add_parser("publish", help="publish approved drafts (dry run by default)")
    p.add_argument("--live", action="store_true", help="actually send posts")
    p.add_argument("--platform", choices=tuple(PLATFORMS))
    p.add_argument("--ignore-schedule", action="store_true", help="do not wait for the slot time")
    p.add_argument("--limit", type=int, default=10, help="max posts per run")
    p.set_defaults(func=cmd_publish)

    p = sub.add_parser("analyze", help="summarize an engagement CSV")
    p.add_argument("csv")
    p.add_argument("--top", type=int, default=5)
    p.add_argument("--out", help="write the markdown report here")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_analyze)

    p = sub.add_parser("pipeline", help="run calendar, drafts, publish, analytics")
    p.add_argument("--live", action="store_true", help="publish approved, due drafts for real")
    p.add_argument("--restart", action="store_true", help="discard saved progress")
    p.add_argument("--stop-after", choices=STEPS)
    p.add_argument("--ignore-schedule", action="store_true", help="do not wait for the slot time")
    p.set_defaults(func=cmd_pipeline)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING, format="%(levelname)s %(message)s"
    )
    try:
        return args.func(args)
    except (CLIError, ConfigError, QueueError, AnalyticsError, PipelineError, KeyError) as exc:
        message = exc.args[0] if isinstance(exc, KeyError) and exc.args else exc
        print(f"error: {message}", file=sys.stderr)
        return 2
