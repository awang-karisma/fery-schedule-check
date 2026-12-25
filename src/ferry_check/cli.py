"""Command line entry point used by the GitHub Actions workflows.

    python -m ferry_check run          # check, store on the data branch, notify, build the site
    python -m ferry_check build-site   # build the Pages site from the data branch only
    python -m ferry_check probe        # fetch and print, write nothing (development)
    python -m ferry_check catalog      # list supported routes; --refresh to re-download them
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import timedelta
from pathlib import Path

from ferry_check.config import ConfigError, load_config
from ferry_check.gitdata import DataBranch
from ferry_check.notify import TemplateError
from ferry_check.pipeline import fetch_all, run_check
from ferry_check.site import build_site
from ferry_check.store import DataStore

log = logging.getLogger("ferry_check")


def _set_outputs(**values) -> None:
    """Write step outputs for later workflow steps (no-op outside GitHub Actions)."""
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as fh:
        for k, v in values.items():
            fh.write(f"{k}={str(v).lower() if isinstance(v, bool) else v}\n")


def _summary(text: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")


def cmd_run(args) -> int:
    config = load_config()
    repo = Path(args.repo)
    data_dir = Path(args.data_dir)
    branch = DataBranch(repo, data_dir, args.branch) if not args.no_git else None
    if branch:
        branch.checkout()
    else:
        data_dir.mkdir(parents=True, exist_ok=True)

    heartbeat = timedelta(minutes=args.heartbeat_minutes) if args.heartbeat_minutes > 0 else None
    outcome = run_check(config, DataStore(data_dir), heartbeat=heartbeat)

    committed = False
    if branch and outcome.written:
        message = outcome.snapshot["generated_at"]
        if not outcome.diff.empty:
            message = f"data: {len(outcome.diff.added)} added, {len(outcome.diff.removed)} removed, " \
                      f"{len(outcome.diff.changed)} changed ({message})"
        else:
            message = f"data: update ({message})"
        committed = branch.commit_and_push(message, push=not args.no_push)

    build_site(Path(args.web_dir), data_dir, Path(args.site_dir))

    total = len(outcome.snapshot["schedules"])
    bookable = sum(1 for s in outcome.snapshot["schedules"] if s["match_available"])
    lines = [f"### Ferry check {outcome.snapshot['generated_at']}",
             f"- schedules in window: {total}, bookable for the query: {bookable}"]
    lines += [f"- {r.name}: **{r.status}** ({len(r.schedules)} schedules){' — ' + r.error if r.error else ''}"
              for r in outcome.results]
    lines.append(f"- differences: {len(outcome.diff.added)} added, {len(outcome.diff.removed)} removed, "
                 f"{len(outcome.diff.changed)} changed; notified: {outcome.notified}")
    print("\n".join(lines))
    _summary("\n".join(lines))
    _set_outputs(changed=not outcome.diff.empty, committed=committed, deploy=outcome.written or args.always_deploy)
    if outcome.notify_errors:
        log.error("Notification failed: %s", "; ".join(outcome.notify_errors))
        return 1  # data was saved; a red run makes the broken channel visible
    if args.fail_on_error and all(not r.ok for r in outcome.results):
        return 1
    return 0


def cmd_build_site(args) -> int:
    data_dir = Path(args.data_dir)
    if not args.no_git:
        DataBranch(Path(args.repo), data_dir, args.branch).checkout()
    build_site(Path(args.web_dir), data_dir, Path(args.site_dir))
    print(f"Site built in {args.site_dir}")
    return 0


def cmd_probe(args) -> int:
    config = load_config()
    for r in fetch_all(config):
        print(json.dumps({**r.info(), "schedules": [s.to_dict() for s in r.schedules]}, ensure_ascii=False, indent=2))
    return 0


def cmd_catalog(args) -> int:
    from ferry_check import catalog

    if args.refresh:
        from ferry_check.catalog.refresh import refresh

        catalog.load_routes.cache_clear()
        catalog.locations.cache_clear()
        refresh(catalog.routes_path())
    from ferry_check.catalog import docs

    if args.update_docs:
        changed = docs.update_docs(Path.cwd())
        print("Updated: " + ", ".join(str(p) for p in changed) if changed else "README.md and docs/routes.md are up to date")
    elif args.markdown:
        print(docs.routes_markdown(), end="")
    else:
        for o, d, by in catalog.routes_table():
            print(f"{o} → {d}: " + "; ".join(f"{catalog.PROVIDER_NAMES[p]} {', '.join(r)}" for p, r in by.items() if r))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ferry-check", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp):
        sp.add_argument("--repo", default=".", help="main repository checkout")
        sp.add_argument("--data-dir", default="data", help="where the data branch is checked out")
        sp.add_argument("--branch", default=os.environ.get("DATA_BRANCH", "data"))
        sp.add_argument("--web-dir", default="web/dist", help="built front end (pnpm --dir web build)")
        sp.add_argument("--site-dir", default="_site")
        sp.add_argument("--no-git", action="store_true", help="use --data-dir as a plain folder")

    run = sub.add_parser("run", help="check, store, notify, build site")
    common(run)
    run.add_argument("--no-push", action="store_true")
    run.add_argument("--heartbeat-minutes", type=int, default=int(os.environ.get("HEARTBEAT_MINUTES", "0")),
                     help="when >0, skip writing unchanged data until it is this old (default 0: write every run, so the page always shows the last run)")
    run.add_argument("--always-deploy", action="store_true")
    run.add_argument("--fail-on-error", action="store_true", help="exit 1 when every provider failed")
    run.set_defaults(func=cmd_run)

    site = sub.add_parser("build-site", help="build the Pages site from the data branch")
    common(site)
    site.set_defaults(func=cmd_build_site)

    probe = sub.add_parser("probe", help="fetch and print without writing")
    probe.set_defaults(func=cmd_probe)

    cat = sub.add_parser("catalog", help="list supported routes (ORIGIN/DESTINATION values)")
    cat.add_argument("--refresh", action="store_true", help="re-download routes.json from both providers")
    cat.add_argument("--markdown", action="store_true", help="print docs/routes.md")
    cat.add_argument("--update-docs", action="store_true",
                     help="rewrite the README location list and docs/routes.md (run from the repo root)")
    cat.set_defaults(func=cmd_catalog)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(levelname)s %(name)s: %(message)s")
    try:
        return args.func(args)
    except (ConfigError, TemplateError) as exc:
        log.error("Configuration error: %s", exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
