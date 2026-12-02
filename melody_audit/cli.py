"""Command-line interface for melody_audit."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import __version__
from .analyze import Analysis, analyze_file
from .checks.common import FAIL, PASS, WARN
from .compare import compare_files
from .config import DEFAULTS, load_config
from .paths import (InputFile, collect_abc_files, normalize_user_path,
                    unique_report_path, write_text)
from .report import (format_comparison, format_comparison_json, format_console_many,
                     format_json, format_markdown)
from .scoring import build_profile_from_analyses, save_profile
from .validation import run_validation, write_last_run


class UsageError(Exception):
    """A problem with the command line or a file it points at (exit code 2)."""


def _add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--config", metavar="PATH", help="YAML file with threshold overrides")
    p.add_argument("--voice", metavar="NAME", help="voice id or name to analyse (default: auto)")
    p.add_argument("--scale", metavar="SPEC", help="target scale, e.g. 'D phrygian' (default: infer)")


def _load_cfg(args: argparse.Namespace) -> Dict[str, Any]:
    cfg_path = normalize_user_path(args.config) if args.config else None
    try:
        return load_config(cfg_path)
    except Exception as exc:  # noqa: BLE001 - surface a clean CLI error
        raise UsageError(f"cannot load config {args.config!r}: {exc}") from exc


def _single_file(spec: str) -> str:
    """Normalise a path that must be exactly one existing file."""
    s = normalize_user_path(spec)
    if Path(s).is_dir():
        raise UsageError(f"{spec}: is a directory; this command takes a single .abc file "
                         f"(use 'analyze' for whole directories)")
    return s


def _exit_for(analyses: List[Analysis], fail_on: str) -> int:
    if fail_on == "none":
        return 0
    bad = {FAIL} if fail_on == "fail" else {FAIL, WARN}
    return 1 if any(r.status in bad for a in analyses for r in a.results) else 0


def _report_format(args: argparse.Namespace) -> str:
    """json / markdown / console -- from the flags, else from the --output extension."""
    if args.json:
        return "json"
    if args.markdown:
        return "markdown"
    if args.output:
        ext = Path(args.output).suffix.lower()
        if ext == ".json":
            return "json"
        if ext in (".md", ".markdown"):
            return "markdown"
    return "console"


_SUFFIX = {"json": ".json", "markdown": ".md", "console": ".txt"}


def _render(analyses: List[Analysis], fmt: str, detail: bool, errors: List[str]) -> str:
    if fmt == "json":
        return format_json(analyses, errors=errors)
    if fmt == "markdown":
        text = format_markdown(analyses, detail=detail)
        if errors:
            text += "\n\n## Files that could not be analysed\n\n" + "\n".join(f"- {e}" for e in errors)
        return text
    text = format_console_many(analyses, detail=detail) if analyses else ""
    if errors:
        text += ("\n\n" if text else "") + "could not be analysed:\n" + "\n".join(f"  {e}" for e in errors)
    return text


def _cmd_analyze(args: argparse.Namespace) -> int:
    cfg = _load_cfg(args)
    items, errors = collect_abc_files(args.files, recursive=args.recursive)
    for problem in errors:
        print(f"error: {problem}", file=sys.stderr)

    analyses: List[Analysis] = []
    ok_items: List[InputFile] = []
    for item in items:
        shown = str(item.path)
        try:
            analyses.append(analyze_file(shown, cfg=cfg, voice=args.voice, scale_spec=args.scale))
            ok_items.append(item)
        except Exception as exc:  # noqa: BLE001 - one bad file must not stop a batch
            msg = str(exc)
            msg = msg if msg.startswith(shown) else f"{shown}: {msg}"
            errors.append(msg)
            print(f"error: {msg}", file=sys.stderr)

    if not analyses:
        if not errors:
            print("error: no input files", file=sys.stderr)
        return 2

    fmt = _report_format(args)
    combined = _render(analyses, fmt, args.detail, errors)
    wrote_files = False

    if args.out_dir:
        out_dir = Path(normalize_user_path(args.out_dir))
        taken: set = set()
        for item, a in zip(ok_items, analyses):
            target = unique_report_path(out_dir, item.rel, _SUFFIX[fmt], taken)
            write_text(target, _render([a], fmt, args.detail, []))
        summary = out_dir / f"_summary{_SUFFIX[fmt]}"
        write_text(summary, combined)
        print(f"wrote {len(analyses)} report(s) + {summary.name} to {out_dir}", file=sys.stderr)
        wrote_files = True

    if args.output:
        out_path = Path(normalize_user_path(args.output))
        write_text(out_path, combined)
        print(f"wrote combined {fmt} report for {len(analyses)} file(s) to {out_path}",
              file=sys.stderr)
        wrote_files = True

    if not wrote_files:
        print(combined)

    if errors:
        return 2
    return _exit_for(analyses, args.fail_on)


def _cmd_compare(args: argparse.Namespace) -> int:
    cfg = _load_cfg(args)
    try:
        cmp = compare_files(_single_file(args.before), _single_file(args.after), cfg=cfg, voice=args.voice,
                            scale_spec=args.scale, allow_regression=args.allow_regression,
                            auto_after=args.auto_after)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(format_comparison_json(cmp))
    else:
        print(format_comparison(cmp, detail=args.detail))
    return 1 if (cmp.invalid or cmp.regressed) else 0


def _cmd_lines(args: argparse.Namespace) -> int:
    cfg = _load_cfg(args)
    try:
        a = analyze_file(_single_file(args.file), cfg=cfg, voice=args.voice, scale_spec=args.scale)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"{a.melody.path}: {len(a.melody.notes)} notes, {len(a.melody.lines)} lines, "
          f"scale {a.scale.name}")
    for ln in a.melody.lines:
        rests = ", ".join(f"{float(r.dur):g}b" for r in ln.inner_rests)
        print(f"  line {ln.idx + 1:3d}  {ln.section:<8} notes={len(ln.notes):3d}  "
              f"span={float(ln.end - ln.start):5.2f}b  src={ln.src_lines}"
              + (f"  inner rests: {rests}" if rests else ""))
    return 0


def _cmd_config(args: argparse.Namespace) -> int:
    try:
        import yaml
    except ImportError:
        import json
        print(json.dumps(DEFAULTS, indent=2))
        return 0
    print("# melody_audit default thresholds")
    print("# Use with:  python -m melody_audit analyze song.abc --config config.yaml")
    print(yaml.safe_dump(DEFAULTS, sort_keys=False))
    return 0


def _cmd_profile(args: argparse.Namespace) -> int:
    """Build a reference profile from a directory of liked scores."""
    cfg = _load_cfg(args)
    items, errors = collect_abc_files([args.path], recursive=args.recursive)
    for problem in errors:
        print(f"error: {problem}", file=sys.stderr)
    analyses: List[Analysis] = []
    for item in items:
        try:
            analyses.append(analyze_file(str(item.path), cfg=cfg, voice=args.voice,
                                         scale_spec=args.scale))
        except Exception as exc:  # noqa: BLE001
            print(f"error: {item.path}: {exc}", file=sys.stderr)
    if not analyses:
        print("error: no ABC files found", file=sys.stderr)
        return 2
    profile = build_profile_from_analyses(analyses, source=args.path, validated=False)
    if args.output:
        out = normalize_user_path(args.output)
        save_profile(profile, out)
        print(f"wrote profile for {len(analyses)} file(s) to {out}", file=sys.stderr)
    else:
        import json
        print(json.dumps(profile, indent=2, ensure_ascii=False))
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    """Run the Phase 4 acceptance test and (optionally) write last_run.json."""
    import json

    cfg = _load_cfg(args)
    try:
        report = run_validation(args.labels, args.criteria, holdout=args.holdout, cfg=cfg,
                                voice=args.voice, scale_spec=args.scale)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        print("hint: fill validation/labels.csv with rated same-lyric runs; see "
              "validation/README.md", file=sys.stderr)
        return 2
    if args.write:
        if report["passed"]:
            out = write_last_run(report)
            print(f"wrote {out}", file=sys.stderr)
        else:
            print("not writing validation/last_run.json: the run did not pass",
                  file=sys.stderr)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        dev, held, all_ = report["dev"], report["holdout"], report["all"]
        print(f"rows {all_['rows']} across {all_['lyrics']} lyric(s); "
              f"pairs {all_['pairs']}")
        print(f"  dev     concordance {dev['pooled_concordance']:.3f} "
              f"CI {dev['bootstrap_95']} p={dev['permutation_p']}")
        print(f"  holdout concordance {held['pooled_concordance']:.3f} "
              f"CI {held['bootstrap_95']} p={held['permutation_p']}")
        print(f"  data requirements: {report['data_requirements']}")
        failed = [k for k, v in all_["checks"].items() if not v]
        print(f"  checks: {'PASS' if report['passed'] else 'FAIL'}"
              + ("" if not failed else f" (failed: {', '.join(failed)})"))
        print(f"  score_validated: {str(report['score_validated']).lower()}")
    return 0 if report["passed"] else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="melody_audit",
        description="Measure the structural shortcomings of ABC melodies and check "
                    "that a revision preserved the things that must not change.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command")

    a = sub.add_parser("analyze", help="analyse ABC files, directories or wildcards")
    a.add_argument("files", nargs="+", metavar="PATH",
                   help="ABC file, directory (all *.abc inside) or wildcard such as 'songs/*.abc'; "
                        "either slash style works")
    _add_common(a)
    a.add_argument("-r", "--recursive", action="store_true",
                   help="descend into sub-directories when a directory is given")
    fmt = a.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true", help="machine-readable JSON")
    fmt.add_argument("--markdown", action="store_true", help="Markdown report")
    a.add_argument("-o", "--output", metavar="FILE",
                   help="write one combined report to FILE instead of stdout "
                        "(format follows --json/--markdown, else the .json/.md extension)")
    a.add_argument("--out-dir", metavar="DIR",
                   help="write one report per input file into DIR (mirrors sub-folders), "
                        "plus a combined _summary file")
    a.add_argument("--detail", action="store_true", help="include per-line evidence")
    a.add_argument("--fail-on", choices=["none", "warn", "fail"], default="fail",
                   help="exit 1 when a check at this level is found (default: fail)")
    a.set_defaults(func=_cmd_analyze)

    c = sub.add_parser("compare", help="compare a revision with its original")
    c.add_argument("before", metavar="BEFORE.abc")
    c.add_argument("after", metavar="AFTER.abc")
    _add_common(c)
    c.add_argument("--json", action="store_true", help="machine-readable JSON")
    c.add_argument("--detail", action="store_true", help="show before/after summaries")
    c.add_argument("--allow-regression", action="store_true",
                   help="do not fail when the revision is not measurably better")
    c.add_argument("--auto-after", action="store_true",
                   help="segment the revision on its own instead of reusing the original's lines")
    c.set_defaults(func=_cmd_compare)

    l = sub.add_parser("lines", help="show how the melody was split into lines")
    l.add_argument("file", metavar="FILE.abc")
    _add_common(l)
    l.set_defaults(func=_cmd_lines)

    pr = sub.add_parser("profile", help="build a liked reference profile (v2)")
    pr.add_argument("path", metavar="DIR", help="directory of liked *.abc files")
    pr.add_argument("-r", "--recursive", action="store_true",
                    help="descend into sub-directories")
    pr.add_argument("-o", "--output", metavar="FILE",
                    help="write the profile JSON to FILE (default: stdout)")
    _add_common(pr)
    pr.set_defaults(func=_cmd_profile)

    va = sub.add_parser("validate", help="run the Phase 4 acceptance test (v2)")
    va.add_argument("labels", nargs="?", metavar="LABELS.csv",
                    help="rated same-lyric runs (default: validation/labels.csv)")
    va.add_argument("--criteria", metavar="FILE",
                    help="acceptance criteria JSON (default: validation/criteria.json)")
    va.add_argument("--holdout", metavar="LYRIC_ID",
                    help="lyric id held out for the second test (default: criteria or last)")
    va.add_argument("--write", action="store_true",
                    help="write validation/last_run.json when the run passes")
    va.add_argument("--json", action="store_true", help="machine-readable report")
    _add_common(va)
    va.set_defaults(func=_cmd_validate)

    cfg = sub.add_parser("config", help="print the default configuration")
    cfg.set_defaults(func=_cmd_config)
    return p


def _force_utf8_output() -> None:
    """Windows consoles often default to a legacy code page; never crash on a title."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


def main(argv: Optional[List[str]] = None) -> int:
    _force_utf8_output()
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    # Convenience: `melody_audit song.abc` means `analyze song.abc`.
    if argv and argv[0] not in ("analyze", "compare", "lines", "config", "profile", "validate") and not argv[0].startswith("-"):
        argv = ["analyze"] + argv
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 2
    try:
        return args.func(args)
    except UsageError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
