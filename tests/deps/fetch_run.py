#!/usr/bin/env python3
"""Offline end-to-end Git transport tests for dopant fetch; never contact a real host."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
QI = ROOT / "build" / ("dopant.exe" if sys.platform == "win32" else "dopant")
PREFIX = "https://github.com/qi-fetch-local/"
REPO_PREFIX = "github.com/qi-fetch-local/"


def git(*argv: str, cwd: Path | None = None, env: dict[str, str] | None = None) -> str:
    p = subprocess.run(["git", *argv], cwd=cwd, env=env, text=True, capture_output=True, timeout=40)
    assert p.returncode == 0, (argv, p.stdout, p.stderr)
    return p.stdout.strip()


def put(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def commit(path: Path, content: str, manifest: dict | None = None) -> str:
    git("init", "-q", path.as_posix())
    git("config", "user.name", "Qi Test", cwd=path)
    git("config", "user.email", "qi@example.invalid", cwd=path)
    put(path / (path.name + ".dp"), content)
    if manifest is not None:
        put(path / "dopant.json", json.dumps(manifest))
    git("add", ".", cwd=path)
    git("commit", "-qm", "test fixture", cwd=path)
    return git("rev-parse", "HEAD", cwd=path)


def manifest(*items: tuple[str, str]) -> dict:
    return {"deps": {alias: {"repo": REPO_PREFIX + alias, "rev": rev} for alias, rev in items}}


def invoke(project: Path, *argv: str, env: dict[str, str], success: bool = True, expect: str = "") -> subprocess.CompletedProcess[str]:
    p = subprocess.run([str(QI), *argv], cwd=project, env=env, text=True, capture_output=True, timeout=60)
    assert (p.returncode == 0) == success, (argv, p.returncode, p.stdout, p.stderr)
    if expect:
        assert expect in p.stdout + p.stderr, (argv, p.stdout, p.stderr)
    return p


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="qi-fetch ") as td:
        tmp = Path(td)
        remotes = tmp / "repositories"
        child_rev = commit(remotes / "child", "pub fun number(): i64 { ret 41 }\n")
        alpha_rev = commit(
            remotes / "alpha",
            'import "child"\npub fun number(): i64 { ret child.number() + 1 }\n',
            manifest(("child", child_rev)),
        )
        parent = tmp / "project"
        parent.mkdir()
        put(parent / "dopant.json", json.dumps(manifest(("alpha", alpha_rev))))
        put(parent / "main.dp", 'import "alpha"\nfun main(): void { println(str(alpha.number())) }\n')
        env = os.environ.copy()
        env.update({
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": f"url.file:///{remotes.as_posix().lstrip('/')}/.insteadOf",
            "GIT_CONFIG_VALUE_0": PREFIX,
        })
        # Ensure local-only URL rewriting is configured before any fetch.
        url = git("ls-remote", PREFIX + "alpha", "HEAD", env=env)
        assert url.startswith(alpha_rev), url

        invoke(parent, "check", "main.dp", env=env, success=False, expect="missing cached dependency")
        invoke(parent, "fetch", env=env, expect="dopant fetch: OK (2 repositories)")
        cache = parent / ".dopant" / "pkg" / "github.com" / "qi-fetch-local"
        alpha = cache / ("alpha@" + alpha_rev)
        child = cache / ("child@" + child_rev)
        assert alpha.is_dir() and child.is_dir()
        assert git("rev-parse", "HEAD", cwd=alpha) == alpha_rev
        assert git("rev-parse", "HEAD", cwd=child) == child_rev
        assert not (alpha / ".dopant-incomplete").exists()
        invoke(parent, "check", "main.dp", env=env, expect="OK")
        invoke(parent, "fetch", env=env, expect="cached " + REPO_PREFIX + "alpha@")
        print("PASS Git pinned revisions, nested manifests, offline check and cache hits")

        # Prevent Git access by unsetting PATH; compilation must still succeed.
        no_git = dict(env, PATH="")
        invoke(parent, "check", "main.dp", env=no_git, expect="OK")
        print("PASS check stays offline without Git on PATH")

        put(alpha / ".dopant-incomplete", "incomplete\n")
        invoke(parent, "check", "main.dp", env=env, success=False, expect="fetch incomplete")
        invoke(parent, "fetch", env=env, expect="fetched " + REPO_PREFIX + "alpha@")
        invoke(parent, "check", "main.dp", env=env, expect="OK")
        print("PASS interrupted cache rejected and recovered")

        git("checkout", "--detach", "--quiet", "HEAD~0", cwd=alpha)
        # Even a valid cached directory must reject a non-matching HEAD.
        other_rev = commit(remotes / "another", "pub fun other(): i64 { ret 1 }\n")
        git("fetch", (remotes / "another").as_posix(), other_rev, cwd=alpha)
        git("checkout", "--quiet", "--detach", other_rev, cwd=alpha)
        invoke(parent, "fetch", env=env, success=False, expect="revision verification")
        git("checkout", "--quiet", "--detach", "--force", alpha_rev, cwd=alpha)
        print("PASS cached HEAD must match the pinned commit")

        # Cross-manifest conflicting revisions cannot silently replace a pinned checkout.
        alt = remotes / "child"
        put(alt / "child.dp", "pub fun number(): i64 { ret 99 }\n")
        git("add", ".", cwd=alt)
        git("commit", "-qm", "second revision", cwd=alt)
        next_rev = git("rev-parse", "HEAD", cwd=alt)
        put(parent / "dopant.json", json.dumps(manifest(("alpha", alpha_rev), ("child", next_rev))))
        invoke(parent, "fetch", env=env, success=False, expect="conflicting dependency revisions")
        print("PASS transitive pin conflict is rejected")

    print("PASS dopant fetch native Git integration")


if __name__ == "__main__":
    main()
