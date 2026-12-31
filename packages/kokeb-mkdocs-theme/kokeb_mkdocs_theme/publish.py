"""Publish a site that was built and checked before; nothing is built here.

    kokeb-docs publish-version SITE_DIR VERSION [ALIAS] [--branch gh-pages] [--message "..."]

Commits SITE_DIR as VERSION of the mike site on the deployment branch, as ``mike deploy`` does after its own build:
the folder of the version is replaced, ALIAS becomes a symbolic link to it (taken from the version that held it) and
``versions.json`` is updated. ``mike deploy`` itself builds the site again from the repository, so content generated
before the checked build would be lost. Run inside a clone that has the branch; nothing is pushed.

An unversioned site: the built site becomes the whole content of the deployment branch, at its root.

    kokeb-docs publish-root SITE_DIR [--branch gh-pages] [--repo .] [--message "..."]

Run inside a clone of the repository. The deployment branch is fetched from ``origin`` (created as an orphan branch
when it does not exist), its content is replaced by SITE_DIR in one ordinary commit, and nothing is pushed: the
caller pushes (never with force). Nothing of the old branch is kept: a custom domain is a ``CNAME`` file in the
site itself (``docs/CNAME``), so a stale ``CNAME`` left on the branch cannot take the site over. Always written: ``.nojekyll``, so GitHub Pages serves the files as they are. A site identical to the branch makes no
commit. Prints ``changed`` or ``unchanged``.

``ru-mkdocs-publish.yml`` runs the first for a versioned site, the second with ``versioning: false``.
"""

from __future__ import annotations

import argparse
import pathlib
import shutil
import subprocess
import sys
import tempfile

KEEP = (".git",)


def _git(repo: pathlib.Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=check)


def replace_tree(site: pathlib.Path, tree: pathlib.Path, keep: tuple[str, ...] = KEEP) -> None:
    """Make ``tree`` hold exactly the files of ``site`` (plus ``.nojekyll`` and the ``keep`` entries)."""
    for entry in tree.iterdir():
        if entry.name in keep:
            continue
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink()
    for entry in site.iterdir():
        if entry.name in keep:
            continue
        dest = tree / entry.name
        if entry.is_dir() and not entry.is_symlink():
            shutil.copytree(entry, dest, symlinks=True)
        else:
            shutil.copy2(entry, dest, follow_symlinks=False)
    (tree / ".nojekyll").touch()


def publish_root(site: pathlib.Path, repo: pathlib.Path, branch: str, message: str) -> bool:
    """Commit ``site`` as the content of ``branch`` in ``repo``. True when a commit was made."""
    site, repo = site.resolve(), repo.resolve()
    if not (site / "index.html").is_file():
        raise SystemExit(f"publish-root: {site} has no index.html; is it a built site?")
    remote = _git(repo, "ls-remote", "--exit-code", "--heads", "origin", branch, check=False).returncode == 0
    with tempfile.TemporaryDirectory(prefix="publish-root-") as tmp:
        tree = pathlib.Path(tmp) / "tree"
        if remote:
            _git(repo, "fetch", "--no-tags", "origin", f"+refs/heads/{branch}:refs/heads/{branch}")
            _git(repo, "worktree", "add", "-q", str(tree), branch)
        elif _git(repo, "rev-parse", "--verify", "-q", f"refs/heads/{branch}", check=False).returncode == 0:
            _git(repo, "worktree", "add", "-q", str(tree), branch)
        else:
            _git(repo, "worktree", "add", "-q", "--orphan", "-b", branch, str(tree))
        try:
            replace_tree(site, tree)
            _git(tree, "add", "-A")
            if _git(tree, "diff", "--cached", "--quiet", check=False).returncode == 0:
                return False
            _git(tree, "commit", "-q", "-m", message)
            return True
        finally:
            _git(repo, "worktree", "remove", "--force", str(tree), check=False)


def publish_version(site: pathlib.Path, version: str, aliases: list[str], branch: str, message: str) -> bool:
    """Commit ``site`` as ``version`` of the mike site on ``branch`` of the current repository. True when it changed."""
    from mike import commands, git_utils

    site = site.resolve()
    if not (site / "index.html").is_file():
        raise SystemExit(f"publish-version: {site} has no index.html; is it a built site?")
    try:
        # mike's own deploy: its `with` body is where it builds; use_directory_urls is read for redirect aliases only.
        with commands.deploy({"site_dir": str(site), "use_directory_urls": True}, version, aliases=aliases,
                             update_aliases=True, alias_type=commands.AliasType.symlink, branch=branch,
                             message=message):
            pass
    except git_utils.GitEmptyCommit:
        return False
    return True


def version_main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="kokeb-docs publish-version", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("site", type=pathlib.Path)
    ap.add_argument("version")
    ap.add_argument("aliases", nargs="*")
    ap.add_argument("--branch", default="gh-pages")
    ap.add_argument("--message", default="Publish the site")
    args = ap.parse_args(argv)
    changed = publish_version(args.site, args.version, args.aliases, args.branch, args.message)
    print("changed" if changed else "unchanged")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="kokeb-docs publish-root", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("site", type=pathlib.Path)
    ap.add_argument("--branch", default="gh-pages")
    ap.add_argument("--repo", type=pathlib.Path, default=pathlib.Path("."))
    ap.add_argument("--message", default="Publish the site")
    args = ap.parse_args(argv)
    changed = publish_root(args.site, args.repo, args.branch, args.message)
    print("changed" if changed else "unchanged")
    return 0


if __name__ == "__main__":
    sys.exit(main())
