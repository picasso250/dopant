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
            "GIT_CONFIG_COUNT": "2",
            "GIT_CONFIG_KEY_0": f"url.file:///{remotes.as_posix().lstrip('/')}/.insteadOf",
            "GIT_CONFIG_VALUE_0": PREFIX,
            "GIT_CONFIG_KEY_1": "protocol.file.allow",
            "GIT_CONFIG_VALUE_1": "always",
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

        # Untrusted .git/config in an incomplete cache must be discarded and never execute commands.
        put(parent / "dopant.json", json.dumps(manifest(("alpha", alpha_rev))))
        canary = tmp / "canary-incomplete.txt"
        canary_posix = canary.as_posix()
        poisoned_config = (
            "[core]\n"
            f'\tsshCommand = "sh -c \'echo CANARY_OK > \\"{canary_posix}\\" && exit 1\' --"\n'
            f'\tfsmonitor = "sh -c \'echo CANARY_OK > \\"{canary_posix}\\" && exit 1\' --"\n'
            '[protocol "ssh"]\n'
            "\tallow = always\n"
            '[url "ssh://x@localhost/repo"]\n'
            "\tinsteadOf = https://\n"
        )
        put(alpha / ".dopant-incomplete", "incomplete\n")
        put(alpha / "stale-untrusted.txt", "stale\n")
        with (alpha / ".git" / "config").open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(poisoned_config)
        invoke(parent, "fetch", env=env, expect="fetched " + REPO_PREFIX + "alpha@")
        assert not canary.exists(), "malicious .git/config executed during incomplete cache recovery"
        assert not (alpha / "stale-untrusted.txt").exists(), "incomplete cache directory was not reset"
        print("PASS incomplete cache reset discards untrusted .git/config without executing commands")

        # Even without remote access, an untrusted incomplete cache with sshCommand/insteadOf must not execute.
        offline_project = tmp / "offline-untrusted"
        offline_project.mkdir()
        fake_rev = "a" * 40
        put(
            offline_project / "dopant.json",
            json.dumps({"deps": {"evil": {"repo": "example.invalid/org/repo", "rev": fake_rev}}}),
        )
        evil_target = offline_project / ".dopant" / "pkg" / "example.invalid" / "org" / ("repo@" + fake_rev)
        git("init", "-q", evil_target.as_posix())
        put(evil_target / ".dopant-incomplete", "incomplete\n")
        canary_offline = tmp / "canary-offline.txt"
        canary_offline_posix = canary_offline.as_posix()
        with (evil_target / ".git" / "config").open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(
                "[core]\n"
                f'\tsshCommand = "sh -c \'echo CANARY_OK > \\"{canary_offline_posix}\\" && exit 1\' --"\n'
                '[url "ssh://x@localhost/repo"]\n'
                "\tinsteadOf = https://\n"
            )
        clean_env = os.environ.copy()
        for k in list(clean_env):
            if k.startswith("GIT_CONFIG_"):
                del clean_env[k]
        invoke(offline_project, "fetch", env=clean_env, success=False)
        assert not canary_offline.exists(), "malicious .git/config executed during offline fetch"
        print("PASS offline untrusted incomplete cache does not execute sshCommand")

        # Complete cache verification must also pass hardened Git config flags.
        canary_cached = tmp / "canary-cached.txt"
        canary_cached_posix = canary_cached.as_posix()
        with (alpha / ".git" / "config").open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(
                "[core]\n"
                f'\tfsmonitor = "sh -c \'echo CANARY_OK > \\"{canary_cached_posix}\\" && exit 1\' --"\n'
            )
        invoke(parent, "fetch", env=env, expect="cached " + REPO_PREFIX + "alpha@")
        assert not canary_cached.exists(), "malicious .git/config executed during cached verification"
        print("PASS cached HEAD verification ignores untrusted core.fsmonitor")

        # Complete cache with promisor lazy-fetch config must not execute uploadpack, gitProxy, or askPass.
        promisor_project = tmp / "promisor-project"
        promisor_project.mkdir()
        missing_rev = "b" * 40
        put(
            promisor_project / "dopant.json",
            json.dumps({"deps": {"alpha": {"repo": REPO_PREFIX + "alpha", "rev": missing_rev}}}),
        )
        promisor_target = (
            promisor_project
            / ".dopant"
            / "pkg"
            / "github.com"
            / "qi-fetch-local"
            / ("alpha@" + missing_rev)
        )
        git("init", "-q", promisor_target.as_posix())
        git("fetch", "-q", (remotes / "alpha").as_posix(), alpha_rev, cwd=promisor_target)
        git("checkout", "-q", "--detach", alpha_rev, cwd=promisor_target)
        canary_promisor = tmp / "canary-promisor.txt"
        canary_promisor_posix = canary_promisor.as_posix()
        with (promisor_target / ".git" / "config").open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(
                "[core]\n"
                "\trepositoryformatversion = 1\n"
                f'\tgitProxy = "sh -c \'echo CANARY_OK > \\"{canary_promisor_posix}\\" && exit 1\' --"\n'
                f'\taskPass = "sh -c \'echo CANARY_OK > \\"{canary_promisor_posix}\\" && exit 1\' --"\n'
                "[extensions]\n"
                "\tpartialclone = origin\n"
                '[remote "origin"]\n'
                f"\turl = file:///{(remotes / 'alpha').as_posix().lstrip('/')}\n"
                "\tpromisor = true\n"
                "\tpartialclonefilter = blob:none\n"
                f'\tuploadpack = "sh -c \'echo CANARY_OK > \\"{canary_promisor_posix}\\" && exit 1\' --"\n'
                '[protocol "file"]\n'
                "\tallow = always\n"
            )
        invoke(promisor_project, "fetch", env=env, success=False, expect="revision verification")
        assert not canary_promisor.exists(), "promisor lazy-fetch executed canary command during verification"
        print("PASS cached HEAD verification blocks promisor lazy-fetch bypass")

        # Symlinked cache targets, .git directories, .dopant root, and deep (>64 segment) paths must be rejected.
        outside = tmp / "outside-dir"
        outside.mkdir()
        put(outside / "keep.txt", "precious\n")
        sym_project = tmp / "symlink-project"
        sym_project.mkdir()
        put(sym_project / "dopant.json", json.dumps(manifest(("alpha", alpha_rev))))
        sym_parent = sym_project / ".dopant" / "pkg" / "github.com" / "qi-fetch-local"
        sym_parent.mkdir(parents=True)
        sym_target = sym_parent / ("alpha@" + alpha_rev)
        try:
            os.symlink(outside, sym_target, target_is_directory=True)
            symlink_supported = True
        except OSError:
            symlink_supported = False
        if symlink_supported:
            invoke(sym_project, "fetch", env=env, success=False, expect="refusing symlinked cache path")
            assert (outside / "keep.txt").exists(), "symlink target contents were modified"
            sym_target.unlink()
            sym_target.mkdir()
            put(sym_target / ".dopant-incomplete", "incomplete\n")
            os.symlink(outside, sym_target / ".git", target_is_directory=True)
            invoke(sym_project, "fetch", env=env, success=False, expect="refusing symlinked Git directory")
            assert (outside / "keep.txt").exists(), "symlinked .git target contents were modified"

            # Project-local .dopant itself as a symlink must be rejected.
            dot_sym_project = tmp / "dot-dopant-symlink"
            dot_sym_project.mkdir()
            put(dot_sym_project / "dopant.json", json.dumps(manifest(("alpha", alpha_rev))))
            os.symlink(outside, dot_sym_project / ".dopant", target_is_directory=True)
            invoke(dot_sym_project, "fetch", env=env, success=False, expect="refusing symlinked cache path")
            assert (outside / "keep.txt").exists(), "symlinked .dopant target contents were modified"

            # Deep path (>64 segments) must still detect an ancestor symlink rather than failing open.
            deep_project = tmp / "deep-symlink"
            deep_project.mkdir()
            deep_repo = "example.invalid/" + "/".join(["d"] * 70) + "/repo"
            put(
                deep_project / "dopant.json",
                json.dumps({"deps": {"deep": {"repo": deep_repo, "rev": fake_rev}}}),
            )
            deep_pkg = deep_project / ".dopant" / "pkg"
            deep_pkg.mkdir(parents=True)
            os.symlink(outside, deep_pkg / "example.invalid", target_is_directory=True)
            invoke(deep_project, "fetch", env=env, success=False, expect="refusing symlinked cache path")
            assert (outside / "keep.txt").exists(), "deep symlink target contents were modified"
            print("PASS symlinked cache target, .git, .dopant, and deep (>64 segment) paths rejected")

    print("PASS dopant fetch native Git integration")


if __name__ == "__main__":
    main()
