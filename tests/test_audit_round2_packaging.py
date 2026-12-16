"""Regression tests for audit round 2 packaging fixes (BUG-001/007/008)."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
RELEASE_WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"
CI_WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
BUILD_APPIMAGE = ROOT / "scripts" / "build-appimage.sh"
FLATPAK_MANIFEST = (
    ROOT / "packaging" / "flatpak" / "io.github.aniviaflome.Crescent.yml"
)
INSTALL_DOC = ROOT / "docs" / "install.md"

LINUXDEPLOY_URL = (
    "https://github.com/linuxdeploy/linuxdeploy/releases/download/"
    "1-alpha-20251107-1/linuxdeploy-x86_64.AppImage"
)
LINUXDEPLOY_PLUGIN_URL = (
    "https://github.com/linuxdeploy/linuxdeploy-plugin-appimage/releases/"
    "download/1-alpha-20250213-1/linuxdeploy-plugin-appimage-x86_64.AppImage"
)
LINUXDEPLOY_SHA256 = (
    "c20cd71e3a4e3b80c3483cef793cda3f4e990aca14014d23c544ca3ce1270b4d"
)
LINUXDEPLOY_PLUGIN_SHA256 = (
    "992d502a248e14ab185448ddf6f6e7d25558cb84d4623c354c3af350c25fccb3"
)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _workflow() -> dict:
    data = yaml.safe_load(_read(RELEASE_WORKFLOW))
    assert isinstance(data, dict)
    return data


def _effective_permissions(workflow: dict, job: dict) -> dict[str, str]:
    perms = job.get("permissions")
    if perms is None:
        perms = workflow.get("permissions")
    assert isinstance(perms, dict), f"expected mapping permissions, got {perms!r}"
    return {str(key): str(value) for key, value in perms.items()}


def _linuxdeploy_install_run() -> str:
    steps = _workflow()["jobs"]["build-appimage"]["steps"]
    for step in steps:
        run = str(step.get("run") or "")
        if "linuxdeploy-x86_64.AppImage" in run and "curl" in run:
            return run
    raise AssertionError("build-appimage has no linuxdeploy download step")


def test_release_workflow_build_jobs_read_only_publish_write():
    workflow = _workflow()
    assert workflow.get("permissions") == {"contents": "read"}
    jobs = workflow["jobs"]

    for job_name in ("build-appimage", "build-flatpak"):
        perms = _effective_permissions(workflow, jobs[job_name])
        assert perms == {"contents": "read"}, job_name
        assert "write" not in perms.values(), job_name

    publish_perms = _effective_permissions(workflow, jobs["publish-release"])
    assert publish_perms.get("contents") == "write"

    # No job other than publish-release may hold write credentials.
    for job_name, job in jobs.items():
        perms = _effective_permissions(workflow, job)
        if job_name == "publish-release":
            assert perms.get("contents") == "write", job_name
        else:
            assert "write" not in perms.values(), job_name


def test_release_workflow_build_jobs_do_not_persist_checkout_credentials():
    jobs = _workflow()["jobs"]
    for job_name in ("build-appimage", "build-flatpak"):
        checkouts = [
            step
            for step in jobs[job_name].get("steps") or []
            if str(step.get("uses", "")).startswith("actions/checkout@")
        ]
        assert checkouts, f"{job_name} has no checkout step"
        for step in checkouts:
            assert step.get("with", {}).get("persist-credentials") is False, job_name


def test_release_workflow_pins_and_verifies_linuxdeploy_downloads():
    raw = _read(RELEASE_WORKFLOW)
    assert "/continuous/" not in raw
    assert "releases/download/continuous" not in raw

    run = _linuxdeploy_install_run()
    assert LINUXDEPLOY_URL in run
    assert LINUXDEPLOY_PLUGIN_URL in run
    assert LINUXDEPLOY_SHA256 in run
    assert LINUXDEPLOY_PLUGIN_SHA256 in run
    assert "curl -fSL" in run
    assert "sha256sum -c" in run
    for url in (LINUXDEPLOY_URL, LINUXDEPLOY_PLUGIN_URL):
        assert "releases/download/continuous" not in url
        assert run.index(url) < run.index("sha256sum -c")
    assert run.index("sha256sum -c") < run.index("chmod +x")


@pytest.mark.parametrize(
    "path",
    [BUILD_APPIMAGE, FLATPAK_MANIFEST],
    ids=["appimage-script", "flatpak-manifest"],
)
def test_packaging_builds_do_not_swallow_translation_compile_failures(path):
    text = _read(path)
    assert re.search(r"build-translations\.sh\s*\|\|\s*true", text) is None
    assert "bash scripts/build-translations.sh" in text


def test_build_translations_script_propagates_real_compile_errors(tmp_path):
    script_src = ROOT / "scripts" / "build-translations.sh"
    work = tmp_path / "repo"
    (work / "scripts").mkdir(parents=True)
    source_dir = ROOT / "src" / "crescent" / "translations"
    ts_dir = work / "src" / "crescent" / "translations"
    ts_dir.mkdir(parents=True)
    shutil.copy2(script_src, work / "scripts" / "build-translations.sh")
    for path in source_dir.glob("*.ts"):
        shutil.copy2(path, ts_dir / path.name)
    for path in source_dir.glob("*.qm"):
        shutil.copy2(path, ts_dir / path.name)
    assert list(ts_dir.glob("*.ts")), "translation sources missing"

    fake_lrelease = tmp_path / "fake-lrelease"
    fake_lrelease.write_text(
        "#!/usr/bin/env bash\n"
        'if [ "${1:-}" = "-version" ]; then\n'
        "  echo 'lrelease 6.8'\n"
        "  exit 0\n"
        "fi\n"
        "exit 1\n",
        encoding="utf-8",
    )
    fake_lrelease.chmod(0o755)
    env = dict(os.environ)
    env["LRELEASE"] = str(fake_lrelease)
    result = subprocess.run(
        ["bash", str(work / "scripts" / "build-translations.sh")],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert result.returncode != 0


def test_install_docs_ruff_command_uses_venv_binary():
    text = _read(INSTALL_DOC)
    assert "nix develop -c .venv/bin/ruff check src tests scripts" in text
    assert "nix develop -c ruff check src tests scripts" not in text


def test_ci_workflow_has_read_only_top_level_permissions():
    data = yaml.safe_load(_read(CI_WORKFLOW))
    assert isinstance(data, dict)
    assert data.get("permissions") == {"contents": "read"}
