#!/usr/bin/env python3
"""normalize-permissions.py - Make agent permissions frictionless but safe.

Rewrites the YAML `permission:` block of OpenCode agent files so that:

  - Safe operations are auto-allowed (`edit: allow`, `bash: {"*": allow}`).
  - Permission (`ask`) is required ONLY for deletion / destructive commands
    (`rm`, `dd`, `mkfs`, `git reset --hard`, `sudo`, `docker rm`, ...).
  - Access outside the workspace asks: `external_directory: {"*": ask}`.
  - Intentional `deny` policies (read-only auditors) are preserved untouched;
    `deny` never prompts, so it adds no friction.

Usage:
  ./audit/normalize-permissions.py --dry-run
  ./audit/normalize-permissions.py ../agents ../environments
  ./audit/normalize-permissions.py --dry-run /path/to/checkout

With no roots it uses sibling checkouts (../agents, ../environments, ../skills,
../research) when present, otherwise the current directory.
"""
from __future__ import annotations

import glob
import os
import re
import sys

# Dangerous / destructive command patterns. Last matching rule wins, so these
# must come AFTER the broad `"*": allow` rule.
DANGEROUS = [
    # filesystem deletion / destruction
    "rm*", "unlink*", "shred*", "truncate *", "dd *",
    "find * -delete*", "find * -exec rm*", "rsync *--delete*",
    # disks / filesystems / volumes
    "mkfs*", "wipefs *", "fdisk *", "sfdisk *", "parted *", "sgdisk *",
    "diskutil erase*", "zpool destroy *", "zfs destroy *",
    "btrfs subvolume delete *", "lvremove *", "vgremove *", "pvremove *",
    # git destructive
    "git push*--force*", "git push*-f*", "git reset --hard*",
    "git clean*-f*", "git clean*-d*", "git branch -D*", "git remote remove *",
    "git restore *", "git checkout -- *", "git stash drop*", "git stash clear*",
    # chained destructive (command after &&, ; or |)
    "*&& rm*", "*&&rm*", "*; rm*", "*;rm*", "*| rm*", "*|rm*",
    "*&& sudo*", "*&&sudo*", "*; sudo*", "*;sudo*", "*| sudo*", "*|sudo*",
    "*&& dd *", "*; dd *", "*&& mkfs*", "*; mkfs*", "*&& shred*", "*; shred*",
    # privilege escalation / ownership
    "sudo *", "doas *", "su", "su *", "runas *",
    "chown -R *", "chgrp -R *", "chmod -R *", "chmod 777 *",
    # service / power / process
    "systemctl poweroff*", "systemctl reboot*", "systemctl halt*",
    "systemctl mask *", "systemctl disable *", "shutdown*", "reboot*",
    "poweroff*", "halt*", "init 0*", "init 6*", "kill -9 *", "killall *",
    "pkill *",
    # users / scheduled jobs
    "userdel *", "groupdel *", "passwd *", "chpasswd *", "crontab -r*",
    # remote code execution / download-and-run
    "curl * | sh*", "curl * | bash*", "curl *|sh*", "curl *|bash*",
    "wget * | sh*", "wget * | bash*", "wget *|sh*", "wget *|bash*",
    "eval *", ":(){*",
    # containers / orchestration
    "docker rm *", "docker rmi *", "docker system prune*",
    "docker volume rm *", "docker *down -v*", "podman rm *",
    "podman rmi *", "kubectl delete *", "helm uninstall *", "helm delete *",
    "terraform destroy*", "tofu destroy*",
    # cloud / databases
    "aws s3 rb *", "aws s3 rm *", "aws ec2 terminate*", "aws iam delete*",
    "gcloud * delete*", "az * delete*", "dropdb *", "mysql *DROP *",
    "psql *DROP *", "psql *drop *",
    # windows
    "del *", "rd /s*", "rmdir /s*", "format *", "diskpart*",
    "Remove-Item *", "remove-item *",
]

# Safe tools that are always allowed when present (deny preserved, ask removed).
SAFE_KEYS = ["read", "glob", "grep", "list", "lsp", "todowrite", "question",
             "webfetch", "websearch", "task", "skill", "write"]

FM_RE = re.compile(r"^---\r?\n(.*?)\r?\n---", re.S)
KEY_RE = re.compile(r"^  ([a-z_]+):\s*(\w+)\s*$")


def parse_permission(fm_lines):
    """Return (start, end, parsed) for the `permission:` block, or None."""
    start = None
    for i, ln in enumerate(fm_lines):
        if ln.rstrip("\r\n") == "permission:":
            start = i
            break
    if start is None:
        return None
    j = start + 1
    while j < len(fm_lines):
        raw = fm_lines[j].rstrip("\r\n")
        if raw.strip() == "" or raw[:1].isspace():
            j += 1
        else:
            break
    block = fm_lines[start:j]
    parsed = {}
    bash_default = None
    bash_kind = None
    for ln in block[1:]:
        raw = ln.rstrip("\r\n")
        m2 = re.match(r"^  bash:\s*(\w+)\s*$", raw)
        if m2:
            bash_kind = "inline"
            bash_default = m2.group(1)
            continue
        if re.match(r"^  bash:\s*$", raw):
            bash_kind = "map"
            continue
        m = KEY_RE.match(raw)
        if m:
            parsed[m.group(1)] = m.group(2)
            continue
    if bash_kind == "map":
        for ln in block:
            mm = re.search(r'"\*":\s*(\w+)', ln)
            if mm:
                bash_default = mm.group(1)
                break
    return start, j, {"keys": parsed, "bash_default": bash_default}


def build_block(parsed):
    keys = parsed["keys"]
    edit = keys.get("edit", "allow")
    if edit != "deny":
        edit = "allow"

    out = ["permission:\n", f"  edit: {edit}\n", "  bash:\n", '    "*": allow\n']
    for pat in DANGEROUS:
        out.append(f'    "{pat}": ask\n')

    out.append("  external_directory:\n")
    out.append('    "*": ask\n')

    for k in SAFE_KEYS:
        if k not in keys:
            continue
        val = keys[k]
        if val != "deny":
            val = "allow"
        out.append(f"  {k}: {val}\n")
    return out


def patch_file(path, dry):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    m = FM_RE.match(text)
    if not m:
        return None
    fm = m.group(1)
    fm_lines = fm.splitlines(keepends=True)
    info = parse_permission(fm_lines)
    if info is None:
        return None
    start, end, parsed = info
    if parsed["bash_default"] == "deny":
        return None  # intentional read-only policy: leave untouched
    new_fm = "".join(fm_lines[:start] + build_block(parsed) + fm_lines[end:])
    if new_fm == fm:
        return None
    if not dry:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text[:m.start(1)] + new_fm + text[m.end(1):])
    return path


def default_roots():
    here = os.path.dirname(os.path.abspath(__file__))
    repo_root = os.path.dirname(os.path.dirname(here))  # .../scripts
    for base in (os.path.dirname(repo_root), repo_root):
        siblings = [os.path.join(base, d) for d in
                    ("agents", "environments", "skills", "research")]
        existing = [d for d in siblings if os.path.isdir(d)]
        if existing:
            return existing
    return ["."]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--dry-run" in sys.argv
    roots = args or default_roots()
    changed, skipped = [], 0
    for root in roots:
        for path in glob.glob(os.path.join(root, "**", "*.md"), recursive=True):
            if "/.git/" in path or path.endswith("README.md"):
                continue
            try:
                r = patch_file(path, dry)
            except Exception as e:  # noqa: BLE001
                print(f"ERR {path}: {e}", file=sys.stderr)
                continue
            if r:
                changed.append(r)
            else:
                skipped += 1
    label = "would patch" if dry else "patched"
    print(f"{label}: {len(changed)} files (skipped/unchanged: {skipped})")
    if dry:
        for p in changed[:20]:
            print("  ", p)
        if len(changed) > 20:
            print(f"   ... and {len(changed) - 20} more")


if __name__ == "__main__":
    main()
