#!/usr/bin/env python3
"""Export an explicit public-file allowlist, without reading private snapshots."""

import argparse
import hashlib
import re
import stat
import sys
import zipfile
from pathlib import Path


ARCHIVE_ROOT = "vm-vpn-network-notes"
PUBLIC_FILES = (
    ".gitignore",
    "README.md",
    "docs/github-publication.md",
    "scripts/export-public.py",
    "skills/vm-vpn-bridge/SKILL.md",
    "skills/vm-vpn-bridge/agents/openai.yaml",
    "skills/vm-vpn-bridge/assets/Chrome-VPN-Info.template.plist",
    "skills/vm-vpn-bridge/assets/autostart.template.plist",
    "skills/vm-vpn-bridge/assets/chrome-vpn-launch.template.zsh",
    "skills/vm-vpn-bridge/assets/pysocks.template.service",
    "skills/vm-vpn-bridge/assets/ssh-config.template",
    "skills/vm-vpn-bridge/assets/ssh-socks-bridge.template.plist",
    "skills/vm-vpn-bridge/references/architecture-and-baseline.md",
    "skills/vm-vpn-bridge/references/macos-local-bridge.md",
    "skills/vm-vpn-bridge/references/new-environment.md",
    "skills/vm-vpn-bridge/references/troubleshooting.md",
    "skills/vm-vpn-bridge/references/workflow-and-operations.md",
    "skills/vm-vpn-bridge/scripts/check-bridge.py",
    "skills/vm-vpn-bridge/scripts/pysocks5-v2.py",
    "skills/vm-vpn-bridge/scripts/render-configs.py",
    "skills/vm-vpn-bridge/scripts/socks5-connect.py",
)


def read_public_files(root):
    if root.is_symlink():
        raise ValueError("package root must not be a symbolic link")
    payload = {}
    for relative_path in sorted(PUBLIC_FILES):
        source = root
        for component in Path(relative_path).parts:
            source = source / component
            if source.is_symlink():
                raise ValueError("symbolic links are not allowed: %s" % relative_path)
        if not stat.S_ISREG(source.stat().st_mode):
            raise ValueError("public source must be a regular file: %s" % relative_path)
        content = source.read_bytes()
        if re.search(rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----", content):
            raise ValueError("private-key marker in public file: %s" % relative_path)
        payload[relative_path] = content
    return payload


def export_public(root, output):
    if output.suffix.lower() != ".zip":
        raise ValueError("output must end in .zip")
    if output.exists() or output.is_symlink():
        raise FileExistsError("refusing to overwrite existing output: %s" % output)
    payload = read_public_files(root)
    manifest = "".join(
        "%s  %s\n" % (hashlib.sha256(content).hexdigest(), relative_path)
        for relative_path, content in sorted(payload.items())
    )
    payload["MANIFEST.sha256"] = manifest.encode("utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as destination:
        try:
            with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for relative_path, content in sorted(payload.items()):
                    entry = zipfile.ZipInfo("%s/%s" % (ARCHIVE_ROOT, relative_path))
                    entry.create_system = 3
                    mode = 0o755 if relative_path.endswith(".py") else 0o644
                    entry.external_attr = (stat.S_IFREG | mode) << 16
                    entry.compress_type = zipfile.ZIP_DEFLATED
                    archive.writestr(entry, content)
        except Exception:
            output.unlink()
            raise
    print("Exported %d public files plus checksum manifest: %s" % (len(PUBLIC_FILES), output))
    print("Private snapshots, generated configs, logs and extra files were not included.")
    print("Review allowed file contents before publishing; this is not a full secret scanner.")


def main():
    root = Path(__file__).absolute().parent.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=str(root / "dist/vm-vpn-network-notes-public.zip"))
    arguments = parser.parse_args()
    try:
        export_public(root, Path(arguments.output).expanduser().absolute())
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        parser.exit(1, "export-public: %s\n" % error)
    return 0


if __name__ == "__main__":
    sys.exit(main())
