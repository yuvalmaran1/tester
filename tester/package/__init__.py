"""
tester.package
==============
Builds a self-contained, offline Windows installer for a tester.

The installer bundles an embeddable CPython (with Tcl/Tk for the launcher window),
every Python dependency (installed from the tester's requirements file), the
tester's own files and a launcher. Shortcuts start a small desktop window
(``tester.desktop``) that runs the tester in the background and opens its web UI.
Station data (``station.json``, database, logs) lives in
``C:\\ProgramData\\<app_id>`` so it survives upgrades and uninstalls.

Usage::

    python -m tester.package build path/to/installer.json --version 1.2.3

See ``doc/installer.md`` for the ``installer.json`` reference.
"""
import fnmatch
import importlib.metadata
import json as std_json
import os
import platform
import re
import shutil
import subprocess
import sys
import urllib.request
import uuid
import zipfile
from pathlib import Path
from typing import List, Literal, Optional

import pyjson5 as json
from pydantic import BaseModel, ConfigDict, Field

from . import templates
from ..manual import MANUAL_FILE, ManualConfig, build_manual
from ..SoftwareIntegrity import write_manifest

PYTHON_EMBED_URL = "https://www.python.org/ftp/python/{v}/python-{v}-embed-amd64.zip"
DEFAULT_EXCLUDE = [
    "**/__pycache__/**", "**/*.pyc", ".git/**", ".github/**", ".venv/**", "venv/**",
    "**/*.db", "logs/**", "build/**", "dist/**", "installer.json", "requirements*.txt",
]


class ToolAsset(BaseModel):
    """External binary or zip archive bundled into ``{app}\\tools`` and added to PATH."""
    model_config = ConfigDict(extra='forbid')

    name: str = Field(description="Human-readable tool name (used for caching and logs)")
    url: str = Field(description="HTTPS URL to a .zip archive or standalone executable")
    extract: List[str] = Field(
        default_factory=lambda: ["*.exe"],
        description="Glob patterns of files to extract from a .zip archive into {app}\\tools",
    )


class InstallerConfig(BaseModel):
    """Contents of ``installer.json`` (JSON5). Paths are relative to the file's folder."""
    model_config = ConfigDict(extra='forbid')

    name: str = Field(description="Display name (window title, Start menu, Apps & features)")
    app_id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_.-]*$",
                        description="Stable identifier: ProgramData folder and upgrade key. Never change it.")
    entry: str = Field(description="Tester script to run, e.g. 'my_tester.py'")
    publisher: str = ""
    version: Optional[str] = Field(None, description="Overridden by --version / TESTER_VERSION")
    requirements: Optional[str] = Field(None, description="pip requirements file installed into the bundle")
    include: List[str] = Field(default_factory=lambda: ["**/*"], description="Glob patterns of files to install")
    exclude: List[str] = Field(default_factory=list, description="Extra glob patterns to leave out")
    data_files: List[str] = Field(default_factory=list,
                                  description="Files copied to the data folder on first install only (e.g. a default station.json)")
    tools: List[ToolAsset] = Field(default_factory=list,
                                   description="External CLI tools downloaded and bundled into {app}\\tools (added to PATH)")
    port: int = Field(5050, ge=1, le=65535, description="Web UI port (sets TESTER_PORT)")
    network: Literal["local", "lan"] = Field(
        "local", description="'local': only this PC can reach the tester (127.0.0.1, no firewall rule); "
                             "'lan': other machines can reach the UI/REST API (0.0.0.0 + firewall rule)")
    icon: Optional[str] = Field(None, description=".ico or .png file for the installer, shortcuts, and desktop window (defaults to tester icon)")
    python_version: Optional[str] = Field(None, description="Embedded CPython version; defaults to the build Python's version")
    manual: Optional[ManualConfig] = Field(None, description="Generate a PDF user manual (see tester.manual)")

    @classmethod
    def load(cls, path) -> "InstallerConfig":
        with open(path, 'r', encoding='utf-8-sig') as f:
            return cls.model_validate(json.load(f))


def _log(msg):
    print(f"[tester.package] {msg}", flush=True)


def _matches(rel: str, patterns) -> bool:
    return any(fnmatch.fnmatch(rel, p) or (p.startswith("**/") and fnmatch.fnmatch(rel, p[3:]))
               for p in patterns)


def collect_files(project: Path, cfg: InstallerConfig, skip: List[Path] = ()) -> List[str]:
    """Project-relative paths (``/``-separated) of the files to install."""
    exclude = DEFAULT_EXCLUDE + cfg.exclude + cfg.data_files
    skip = [s.resolve() for s in skip]
    files = []
    for path in sorted(project.rglob("*")):
        if not path.is_file() or any(s == path.resolve() or s in path.resolve().parents for s in skip):
            continue
        rel = path.relative_to(project).as_posix()
        if _matches(rel, cfg.include) and not _matches(rel, exclude):
            files.append(rel)
    return files


def numeric_version(version: str) -> str:
    """Windows file version (a.b.c.d) from a free-form version string."""
    parts = [int(p) for p in re.findall(r"\d+", version)[:4]]
    return ".".join(str(p) for p in (parts + [0, 0, 0, 0])[:4])


def app_guid(app_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"tester-installer:{app_id}")).upper()


def _iss(value) -> str:
    """Escape a value for an Inno Setup string (braces start constants, quotes are doubled)."""
    return str(value).replace("{", "{{").replace('"', '""')


def render_iss(cfg: InstallerConfig, version: str, stage: Path, output: Path,
               icon: Optional[Path], has_data: bool) -> str:
    name = _iss(cfg.name)
    data_dir = f"{{commonappdata}}\\{cfg.app_id}"
    def firewall(verb):
        return f'advfirewall firewall {verb} rule name=""{name}""'
    launch = ('Filename: "{app}\\python\\pythonw.exe"; Parameters: """{app}\\launcher.py"""; '
              'WorkingDir: "{app}\\app"')
    icon_arg = '; IconFilename: "{app}\\app.ico"' if icon else ""
    lines = [
        "; Generated by tester.package - do not edit",
        "[Setup]",
        f"AppId={{{{{app_guid(cfg.app_id)}}}",
        f"AppName={name}",
        f"AppVersion={_iss(version)}",
        f"AppVerName={name} {_iss(version)}",
        f"AppPublisher={_iss(cfg.publisher)}",
        f"VersionInfoVersion={numeric_version(version)}",
        f"DefaultDirName={{autopf}}\\{name}",
        f"DefaultGroupName={name}",
        "DisableProgramGroupPage=yes",
        "PrivilegesRequired=admin",
        "ArchitecturesAllowed=x64compatible",
        "ArchitecturesInstallIn64BitMode=x64compatible",
        "WizardStyle=modern",
        "Compression=lzma2",
        "SolidCompression=yes",
        "CloseApplications=yes",
        "RestartApplications=no",
        f"OutputDir={output}",
        f"OutputBaseFilename={cfg.app_id}-{_iss(version)}-setup",
        "UninstallDisplayIcon=" + ("{app}\\app.ico" if icon else "{app}\\python\\pythonw.exe"),
    ]
    if icon:
        lines.append(f"SetupIconFile={icon}")
    lines += ["", "[Tasks]",
              'Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"',
              f'Name: "autostart"; Description: "Start {name} when Windows starts"; '
              'GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked',
              "",
              "[Dirs]",
              # Operators run the tester under their own account and must be able to write station data
              f'Name: "{data_dir}"; Permissions: users-modify; Flags: uninsneveruninstall',
              "",
              "[InstallDelete]",
              # Remove the previous version's bundle so no stale modules survive an upgrade
              'Type: filesandordirs; Name: "{app}\\python"',
              'Type: filesandordirs; Name: "{app}\\app"',
              'Type: filesandordirs; Name: "{app}\\tools"',
              "",
              "[Files]",
              f'Source: "{stage}\\files\\*"; DestDir: "{{app}}"; Flags: ignoreversion recursesubdirs createallsubdirs']
    if has_data:
        lines.append(f'Source: "{stage}\\data\\*"; DestDir: "{data_dir}"; '
                     "Flags: onlyifdoesntexist uninsneveruninstall recursesubdirs createallsubdirs")
    if icon:
        lines.append(f'Source: "{icon}"; DestDir: "{{app}}"; DestName: "app.ico"')
    lines += ["", "[Icons]",
              f'Name: "{{group}}\\{name}"; {launch}{icon_arg}',
              f'Name: "{{autodesktop}}\\{name}"; {launch}{icon_arg}; Tasks: desktopicon',
              f'Name: "{{commonstartup}}\\{name}"; {launch}{icon_arg}; Tasks: autostart',
              f'Name: "{{group}}\\{name} data folder"; Filename: "{data_dir}"',
              *([f'Name: "{{group}}\\{name} User Manual"; Filename: "{{app}}\\app\\{MANUAL_FILE}"']
                if cfg.manual is not None else []),
              f'Name: "{{group}}\\Uninstall {name}"; Filename: "{{uninstallexe}}"',
              "",
              "[Run]",
              # Always remove the rule first: also cleans up after switching from 'lan' to 'local'
              f'Filename: "{{sys}}\\netsh.exe"; Parameters: "{firewall("delete")}"; Flags: runhidden']
    if cfg.network == "lan":
        lines.append(f'Filename: "{{sys}}\\netsh.exe"; Parameters: "{firewall("add")} dir=in action=allow '
                     f'protocol=TCP localport={cfg.port}"; Flags: runhidden; StatusMsg: "Adding firewall rule..."')
    lines += [f'{launch}; Description: "Start {name}"; Flags: postinstall nowait skipifsilent runasoriginaluser',
              "",
              "[UninstallRun]",
              # Stop a running instance (it holds the bundled Python open)
              'Filename: "{sys}\\WindowsPowerShell\\v1.0\\powershell.exe"; '
              'Parameters: "-NoProfile -Command ""Get-Process | Where-Object {{ $_.Path -like \'{app}\\*\' } '
              '| Stop-Process -Force"""; Flags: runhidden; RunOnceId: "StopTester"',
              f'Filename: "{{sys}}\\netsh.exe"; Parameters: "{firewall("delete")}"; '
              'Flags: runhidden; RunOnceId: "RemoveFirewallRule"']
    return "\n".join(lines) + "\n"


def _download(url: str, dest: Path) -> Path:
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    _log(f"Downloading {url}")
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(url, timeout=120) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    tmp.replace(dest)
    return dest


def find_iscc(explicit: Optional[str] = None) -> Optional[str]:
    candidates = [explicit, os.environ.get("ISCC"), shutil.which("iscc")]
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
        if base:
            candidates.append(os.path.join(base, "Inno Setup 6", "ISCC.exe"))
    return next((c for c in candidates if c and os.path.isfile(c)), None)


def bundle_tkinter(python_dir: Path, host_prefix: Path = Path(sys.base_prefix)):
    """Copy tkinter and Tcl/Tk from the build Python (the embeddable zip has neither)."""
    dlls = host_prefix / "DLLs"
    # zlib1.dll is a dependency of tcl86t.dll
    binaries = [f for pattern in ("_tkinter*.pyd", "tcl*.dll", "tk*.dll", "zlib*.dll") for f in dlls.glob(pattern)]
    if not (host_prefix / "Lib" / "tkinter").is_dir() or not binaries or not (host_prefix / "tcl").is_dir():
        raise RuntimeError(f"tkinter/Tcl/Tk not found in the build Python ({host_prefix}); "
                           "use a python.org build with Tcl/Tk installed")
    for f in binaries:
        shutil.copy2(f, python_dir / f.name)
    shutil.copytree(host_prefix / "Lib" / "tkinter", python_dir / "tkinter",
                    ignore=shutil.ignore_patterns("__pycache__", "test*"))
    shutil.copytree(host_prefix / "tcl", python_dir / "tcl",
                    ignore=shutil.ignore_patterns("*.lib", "*.sh", "nmake"))


def bundle_tools(tools: List[ToolAsset], tools_dir: Path, cache: Path) -> List[Path]:
    """Download and stage external CLI tools into ``tools_dir``."""
    if not tools:
        return []
    tools_dir.mkdir(parents=True, exist_ok=True)
    staged: List[Path] = []
    for tool in tools:
        url_name = Path(tool.url.split("?", 1)[0]).name or f"{tool.name}.bin"
        archive_path = _download(tool.url, cache / "tools" / f"{tool.name}-{url_name}")
        if archive_path.suffix.lower() == ".zip":
            matched = 0
            with zipfile.ZipFile(archive_path) as z:
                for member in z.infolist():
                    if member.is_dir():
                        continue
                    rel = member.filename.replace("\\", "/")
                    if _matches(rel, tool.extract) or _matches(Path(rel).name, tool.extract):
                        dest = tools_dir / Path(rel).name
                        with z.open(member) as src, open(dest, "wb") as out:
                            shutil.copyfileobj(src, out)
                        staged.append(dest)
                        matched += 1
            if matched == 0:
                raise RuntimeError(
                    f"Tool '{tool.name}' archive ({archive_path.name}) matched no files for {tool.extract}"
                )
            _log(f"Bundled tool '{tool.name}': {matched} file(s) -> {tools_dir}")
        else:
            dest = tools_dir / url_name
            shutil.copy2(archive_path, dest)
            staged.append(dest)
            _log(f"Bundled tool '{tool.name}': {dest.name} -> {tools_dir}")
    return staged


def build_manual_for(cfg: InstallerConfig, project: Path, output: Path, version: str) -> Path:
    """Generate the user manual described by ``cfg.manual``."""
    _log(f"Generating user manual {output.name}")
    return build_manual(project, output, name=cfg.name, version=version, publisher=cfg.publisher,
                        config=cfg.manual or ManualConfig(), url=f"http://127.0.0.1:{cfg.port}/",
                        data_dir=f"C:\\ProgramData\\{cfg.app_id}")


def _run(cmd, **kw):
    _log(" ".join(str(c) for c in cmd))
    kw.setdefault('check', True)
    return subprocess.run([str(c) for c in cmd], **kw)


DEFAULT_ICON = Path(__file__).resolve().parent.parent / "Assets" / "app.ico"


def resolve_icon(cfg: InstallerConfig, project: Path, stage: Path) -> Optional[Path]:
    """Return a .ico path for the installer/shortcuts, converting PNGs or falling back to default."""
    if cfg.icon:
        src = (project / cfg.icon).resolve()
        if not src.is_file():
            raise FileNotFoundError(f"icon file not found: {src}")
        if src.suffix.lower() == ".ico":
            return src
        from PIL import Image
        stage.mkdir(parents=True, exist_ok=True)
        dest = stage / "app.ico"
        with Image.open(src) as img:
            img.convert("RGBA").save(
                dest,
                format="ICO",
                sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
            )
        return dest
    return DEFAULT_ICON if DEFAULT_ICON.is_file() else None


def write_release_manifest(app_dir: Path, site_packages: Path, cfg: "InstallerConfig", version: str) -> dict:
    """Hash the staged tester files and the bundled framework into ``release-manifest.json``
    (see :mod:`tester.SoftwareIntegrity`). Must run after every app file is staged."""
    fw_dir = site_packages / "tester"
    if not fw_dir.is_dir():
        raise RuntimeError(f"the tester framework is not bundled ({fw_dir}); add it to requirements")
    fw_version = next((d.version for d in importlib.metadata.distributions(path=[str(site_packages)])
                       if (d.metadata.get("Name") or "").lower() == "tester"), "")
    return write_manifest(app_dir, version=version, app_id=cfg.app_id, framework_version=fw_version,
                          fw_dir=fw_dir)


def build(config_path, output_dir="dist", version=None, cache_dir=None, python_zip=None,
          iscc=None, compile_installer=True) -> Path:
    """Build the installer. Returns the setup.exe path (or the staging folder when not compiling)."""
    config_path = Path(config_path).resolve()
    project = config_path.parent
    cfg = InstallerConfig.load(config_path)
    version = version or os.environ.get("TESTER_VERSION") or cfg.version or "0.0.0"
    output = Path(output_dir).resolve()
    cache = Path(cache_dir or Path.home() / ".cache" / "tester-package").resolve()
    stage = output / "build" / cfg.app_id
    files_dir, data_dir = stage / "files", stage / "data"

    if platform.system() != "Windows":
        raise RuntimeError("Installers can only be built on Windows")
    if not (project / cfg.entry).is_file():
        raise FileNotFoundError(f"entry script not found: {project / cfg.entry}")
    py_version = cfg.python_version or platform.python_version()
    if py_version.split(".")[:2] != platform.python_version().split(".")[:2]:
        raise RuntimeError(f"python_version {py_version} must match the build Python's minor version "
                           f"({platform.python_version()}) so binary wheels are compatible")

    _log(f"Building {cfg.name} {version} (Python {py_version})")
    if stage.exists():
        shutil.rmtree(stage)
    files_dir.mkdir(parents=True)

    # 1. Embedded Python (+ Tcl/Tk for the launcher window)
    embed = Path(python_zip) if python_zip else _download(
        PYTHON_EMBED_URL.format(v=py_version), cache / f"python-{py_version}-embed-amd64.zip")
    python_dir = files_dir / "python"
    with zipfile.ZipFile(embed) as z:
        z.extractall(python_dir)
    pth = next(python_dir.glob("python*._pth"))
    zip_name = next(python_dir.glob("python*.zip")).name
    pth.write_text(templates.PTH.format(zip_name=zip_name), encoding="ascii")
    site_packages = python_dir / "Lib" / "site-packages"
    site_packages.mkdir(parents=True)
    bundle_tkinter(python_dir)

    # 2. Dependencies (installed with the build Python, which matches the embedded one)
    if cfg.requirements:
        _run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
              "--target", site_packages, "-r", project / cfg.requirements], cwd=project)
    if cfg.tools:
        bundle_tools(cfg.tools, files_dir / "tools", cache)

    # 3. Tester files, default data files and launcher
    for rel in collect_files(project, cfg, skip=[output, config_path]):
        dest = files_dir / "app" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(project / rel, dest)
    for rel in cfg.data_files:
        src = project / rel
        if not src.is_file():
            raise FileNotFoundError(f"data file not found: {src}")
        dest = data_dir / Path(rel).name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
    if cfg.manual is not None:
        manual = build_manual_for(cfg, project, files_dir / "app" / MANUAL_FILE, version)
        # Also publish the manual next to the installer (release asset)
        output.mkdir(parents=True, exist_ok=True)
        shutil.copy2(manual, output / f"{cfg.app_id}-{version}-user-manual.pdf")
    (files_dir / "launcher.py").write_text(templates.LAUNCHER.format(
        name=cfg.name, entry=Path(cfg.entry).as_posix(), app_id=cfg.app_id, port=str(cfg.port),
        host="0.0.0.0" if cfg.network == "lan" else "127.0.0.1"),
        encoding="utf-8")
    release = write_release_manifest(files_dir / "app", site_packages, cfg, version)
    _log(f"Release manifest: {len(release['app'])} app + {len(release['framework'])} framework files, "
         f"release hash {release['release_hash']}")

    # 4. Byte-compile with the embedded interpreter, then start the bundled tester once
    embedded = python_dir / "python.exe"
    subprocess.run([str(embedded), "-m", "compileall", "-q", "-j", "0", str(files_dir / "app"),
                    str(site_packages), str(python_dir / "tkinter")],
                   check=False, stdout=subprocess.DEVNULL)
    smoke_data = stage / "smoke-test-data"
    if data_dir.exists():
        shutil.copytree(data_dir, smoke_data)
    env = dict(os.environ, TESTER_DATA_DIR=str(smoke_data), TESTER_NO_BROWSER="1")
    env.pop("TESTER_APP_DIR", None)
    smoke = _run([embedded, files_dir / "launcher.py", "--smoke-test"], env=env,
                 capture_output=True, text=True, check=False, timeout=180)
    report = smoke.stdout.strip().splitlines()[-1] if smoke.stdout.strip() else "{}"
    if smoke.returncode != 0:
        raise RuntimeError(f"bundle smoke test failed: {report}\n{smoke.stderr[-3000:]}")
    _log(f"Smoke test passed: {report}")
    if std_json.loads(report).get("software") != "verified":
        raise RuntimeError(f"bundled tester does not match its release manifest: {report}")
    if data_dir.exists() and not std_json.loads(report).get("ready"):
        _log("warning: the bundled tester is not ready with the default data files")
    shutil.rmtree(smoke_data, ignore_errors=True)

    # 5. Inno Setup script
    icon = resolve_icon(cfg, project, stage)
    iss = stage / f"{cfg.app_id}.iss"
    iss.write_text(render_iss(cfg, version, stage, output, icon, data_dir.exists()), encoding="utf-8-sig")
    _log(f"Staged files in {stage}")
    if not compile_installer:
        return stage

    compiler = find_iscc(iscc)
    if not compiler:
        raise RuntimeError("Inno Setup 6 (ISCC.exe) not found; install it or pass --iscc / set ISCC")
    _run([compiler, "/Q", iss])
    setup = output / f"{cfg.app_id}-{version}-setup.exe"
    _log(f"Installer: {setup}")
    return setup
