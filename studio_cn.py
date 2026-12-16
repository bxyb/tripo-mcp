"""Restricted, offline MCP entry point and optional interactive Studio CN client."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile

VIEWS = ("front", "back", "left", "right")
LIMIT = 10 * 1024 * 1024
PROFILE = """current_profile: cn
profiles:
  cn:
    base_url: https://api-cn.tripo3d.com/v2/studio
    auth_url: https://auth-cn.tripo3d.com
    origin: https://studio.tripo3d.com
    output_format: json
"""


def snapshot(root):
    """Only fixed filenames. Submit the same bytes the user reviewed."""
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Expected an image directory")
    files, issues, hashes = {}, [], set()
    for view in VIEWS:
        choices = [root / (view + ext) for ext in (".png", ".jpg", ".jpeg")]
        matches = [p for p in choices if p.exists() or p.is_symlink()]
        if len(matches) != 1:
            issues.append(view + (": missing" if not matches else ": ambiguous"))
            continue
        path = matches[0]
        if (path.is_symlink() or path.resolve().parent != root or not path.is_file()
                or path.stat().st_nlink != 1 or path.stat().st_size > LIMIT):
            issues.append(view + ": unsafe or oversized")
            continue
        with path.open("rb") as stream:
            data = stream.read(LIMIT + 1)
        magic = b"\x89PNG\r\n\x1a\n" if path.suffix == ".png" else b"\xff\xd8\xff"
        if len(data) > LIMIT or not data.startswith(magic):
            issues.append(view + ": invalid header or size")
            continue
        digest = hashlib.sha256(data).hexdigest()
        if digest in hashes:
            issues.append(view + ": duplicate bytes")
        hashes.add(digest)
        files[path.name] = data
    return {"ready": not issues, "issues": issues, "files": list(files),
            "visibility": "private", "texture": False, "geometry": "detailed"}, files


def serve(root):
    # Reuse the upstream stdio dispatcher, replacing both discovery and lookup.
    upstream = runpy.run_path(str(Path(__file__).with_name("tripo-mcp.py")))

    def check(args):
        if args:
            raise ValueError("This tool accepts no arguments")
        try:
            return json.dumps(snapshot(root)[0])
        except OSError:
            raise ValueError("Cannot inspect image directory") from None

    tool = dict(name="studio_cn_check", description="Offline four-view preflight",
                inputSchema={"type": "object", "properties": {}, "additionalProperties": False},
                run=check)
    upstream["main"](registry={tool["name"]: tool},
                     instructions="Offline checks only. No login, upload or generation.")


def environment(home):
    env = {k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR"}}
    env.update(HOME=str(home), USERPROFILE=str(home), TEMP=str(home), TMP=str(home),
               TMPDIR=str(home), TRIPO_PROFILE="cn", CI="1", TRIPO_NO_UPDATE_CHECK="1",
               TRIPO_NO_SKILLS_CHECK="1", NO_COLOR="1")
    return env


def verify(path, digest):
    if not path.is_absolute() or not path.is_file() or path.is_symlink():
        raise ValueError("Provide an absolute path to a trusted CLI executable")
    if os.name == "nt" and path.suffix.lower() != ".exe":
        raise ValueError("Expected an exe")
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("CLI SHA-256 mismatch")


def session(args, home, files):
    config = home / ".tripo"
    config.mkdir(mode=0o700)
    (config / "config.yaml").write_text(PROFILE, encoding="ascii")

    def call(*command, login=False):
        verify(args.cli, args.sha256)
        result = subprocess.run([str(args.cli), *command], env=environment(home),
                                cwd=home, timeout=240, check=True,
                                stdin=None if login else subprocess.DEVNULL,
                                stdout=None if login else subprocess.PIPE,
                                stderr=None if login else subprocess.PIPE)
        if not login:
            return json.loads(result.stdout)

    if input("Email login to CN Studio in a temporary profile. Type LOGIN: ") != "LOGIN":
        return
    call("auth", "login", "--output-format", "text", login=True)
    data = call("account", "balance", "--output-format", "json")
    balance = (data.get("wallet") or {}).get("total_credit")
    if type(balance) is not int or balance < 0:
        raise ValueError("Unexpected balance response; stopped")
    print("Studio CN credits:", balance)
    if args.mode != "submit" or not balance:
        return
    print("Upload to Studio CN in front/back/left/right order:", ", ".join(files))
    print("One private detailed model, textures off, CLI default model. Cost unknown.")
    if input("This may spend credits. Type UPLOAD AND SPEND: ") != "UPLOAD AND SPEND":
        return
    paths = []
    for name, data in files.items():
        path = home / name
        with path.open("xb") as stream:
            stream.write(data)
        paths.append(str(path))
    response = call("generate", "multiview", "--visibility", "private", "--texture=false",
                    "--geometry-quality", "detailed", "--output-format", "json", "--", *paths)
    task = response.get("operator_id")
    if not isinstance(task, str) or not re.fullmatch(r"[\w.-]{1,128}", task):
        raise ValueError("Unknown response")
    print("Task:", task)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["check", "mcp", "balance", "submit"])
    parser.add_argument("--images", type=Path)
    parser.add_argument("--cli", type=Path)
    parser.add_argument("--sha256")
    args = parser.parse_args()
    files = {}
    if args.mode != "balance":
        if not args.images:
            parser.error("--images required")
        if args.mode == "mcp":
            return serve(args.images)
        report, files = snapshot(args.images)
        print(json.dumps(report))
        if not report["ready"]:
            return 2
        if args.mode == "check":
            return 0
    if not (sys.stdin.isatty() and sys.stdout.isatty() and args.cli and args.sha256):
        parser.error("Requires interactive terminal, --cli and --sha256")
    verify(args.cli, args.sha256)
    with tempfile.TemporaryDirectory(prefix="studio-cn-") as directory:
        session(args, Path(directory), files)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError, EOFError):
        sys.exit("Studio CN operation failed. Check Studio history before retrying a submission.")
