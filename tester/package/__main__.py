import argparse
import os
import sys
from pathlib import Path

from . import InstallerConfig, build, build_manual_for


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m tester.package",
                                     description="Build an offline Windows installer (and user manual) for a tester.")
    sub = parser.add_subparsers(dest="command", required=True)

    b = sub.add_parser("build", help="build the installer described by installer.json")
    b.add_argument("config", nargs="?", default="installer.json", help="path to installer.json")
    b.add_argument("--version", help="installer version (default: TESTER_VERSION or installer.json)")
    b.add_argument("--output", default="dist", help="output folder (default: dist)")
    b.add_argument("--cache", help="download cache folder")
    b.add_argument("--python-zip", help="local embeddable Python zip (offline builds)")
    b.add_argument("--iscc", help="path to Inno Setup's ISCC.exe")
    b.add_argument("--no-compile", action="store_true", help="stage files and .iss only")

    m = sub.add_parser("manual", help="generate only the PDF user manual")
    m.add_argument("config", nargs="?", default="installer.json", help="path to installer.json")
    m.add_argument("--version", help="version printed in the manual")
    m.add_argument("--output", default="dist/user-manual.pdf", help="PDF path (default: dist/user-manual.pdf)")
    args = parser.parse_args(argv)

    try:
        if args.command == "build":
            build(args.config, output_dir=args.output, version=args.version, cache_dir=args.cache,
                  python_zip=args.python_zip, iscc=args.iscc, compile_installer=not args.no_compile)
        else:
            config = Path(args.config).resolve()
            cfg = InstallerConfig.load(config)
            version = args.version or os.environ.get("TESTER_VERSION") or cfg.version or "0.0.0"
            print(build_manual_for(cfg, config.parent, Path(args.output).resolve(), version))
    except Exception as e:
        print(f"[tester.package] error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
