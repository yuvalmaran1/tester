import argparse
import sys

from . import build


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m tester.package",
                                     description="Build an offline Windows installer for a tester.")
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build", help="build the installer described by installer.json")
    b.add_argument("config", nargs="?", default="installer.json", help="path to installer.json")
    b.add_argument("--version", help="installer version (default: TESTER_VERSION or installer.json)")
    b.add_argument("--output", default="dist", help="output folder (default: dist)")
    b.add_argument("--cache", help="download cache folder")
    b.add_argument("--python-zip", help="local embeddable Python zip (offline builds)")
    b.add_argument("--iscc", help="path to Inno Setup's ISCC.exe")
    b.add_argument("--no-compile", action="store_true", help="stage files and .iss only")
    args = parser.parse_args(argv)

    try:
        build(args.config, output_dir=args.output, version=args.version, cache_dir=args.cache,
              python_zip=args.python_zip, iscc=args.iscc,
              compile_installer=not args.no_compile)
    except Exception as e:
        print(f"[tester.package] error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
