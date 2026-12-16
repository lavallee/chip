"""Package-root confinement tests across manifest, fixtures, and packaging."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from chip.errors import ChipError, FixtureError, ManifestError
from chip.fixtures import load_fixtures, validate_fixture_coverage
from chip.manifest import load_chip_package, load_manifest, split_schema_ref
from chip.packaging import _module_is_importable, package_digest, preflight, split_entrypoint

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
PUB = EXAMPLES / "publication-attention"


def _write_valid_package(pkg: Path, manifest_dict: dict) -> None:
    """Create a minimal package with chip.json and all declared schemas on disk."""
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "chip.json").write_text(json.dumps(manifest_dict), encoding="utf-8")
    m = load_manifest(manifest_dict)
    for ref in m.schema_refs():
        file_path, _ = split_schema_ref(ref)
        p = pkg / file_path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"$id": ref, "type": "object"}), encoding="utf-8")


def _write_fixture_tree(base: Path) -> None:
    """Create a complete §7-compliant fixture tree under ``base``."""
    base.mkdir(parents=True, exist_ok=True)
    cases = [
        ("positive", "positive", {"responseKind": "claim"}),
        ("quiet", "quiet", {"responseKind": "quiet", "noEffect": True}),
        ("failure", "failure", {"errorClass": "EnvelopeError"}),
        ("adversarial", "adversarial", {"noEffect": True}),
    ]
    for name, kind, expected in cases:
        d = base / name
        d.mkdir(exist_ok=True)
        (d / "fixture.json").write_text(
            json.dumps({"kind": kind, "input": {"id": f"sig-{name}"}, "expected": expected}),
            encoding="utf-8",
        )


# ---------------------------------------------------------------------------
# Manifest schema confinement (load_chip_package)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_ref",
    [
        "../../outside.json@1",
        "../outside.json",
        "/etc/hosts",
    ],
)
def test_manifest_rejects_traversal_and_absolute_schema_refs(
    publication_attention_manifest, tmp_path, bad_ref
):
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps({"type": "object"}), encoding="utf-8")
    pkg = tmp_path / "nested" / "pkg"
    _write_valid_package(pkg, publication_attention_manifest)

    publication_attention_manifest["contract"]["inputs"][0]["schema"] = bad_ref
    (pkg / "chip.json").write_text(
        json.dumps(publication_attention_manifest), encoding="utf-8"
    )
    with pytest.raises(ManifestError):
        load_chip_package(pkg)


def test_manifest_rejects_absolute_path_even_inside_package(
    publication_attention_manifest, tmp_path
):
    pkg = tmp_path / "pkg"
    _write_valid_package(pkg, publication_attention_manifest)
    abs_schema = str((pkg / "schemas" / "publication-signal.json").resolve())
    publication_attention_manifest["contract"]["inputs"][0]["schema"] = f"{abs_schema}@1"
    (pkg / "chip.json").write_text(
        json.dumps(publication_attention_manifest), encoding="utf-8"
    )
    with pytest.raises(ManifestError, match="relative path"):
        load_chip_package(pkg)


def test_manifest_rejects_symlinked_schema_escaping_root(
    publication_attention_manifest, tmp_path
):
    outside = tmp_path / "secret.json"
    outside.write_text(json.dumps({"type": "object"}), encoding="utf-8")
    pkg = tmp_path / "pkg"
    _write_valid_package(pkg, publication_attention_manifest)

    schema_file = pkg / "schemas" / "publication-signal.json"
    schema_file.unlink()
    schema_file.symlink_to(outside)

    with pytest.raises(ManifestError, match="outside package root"):
        load_chip_package(pkg)


def test_manifest_rejects_symlinked_chip_json_escaping_root(
    publication_attention_manifest, tmp_path
):
    outside = tmp_path / "outside-chip.json"
    outside.write_text(json.dumps(publication_attention_manifest), encoding="utf-8")
    pkg = tmp_path / "pkg"
    _write_valid_package(pkg, publication_attention_manifest)
    (pkg / "chip.json").unlink()
    (pkg / "chip.json").symlink_to(outside)

    with pytest.raises(ManifestError, match="outside package root"):
        load_chip_package(pkg)


def test_manifest_allows_in_package_schema_symlink(publication_attention_manifest, tmp_path):
    pkg = tmp_path / "pkg"
    _write_valid_package(pkg, publication_attention_manifest)
    target = pkg / "schemas" / "real-signal.json"
    target.write_text(json.dumps({"type": "object"}), encoding="utf-8")
    schema_file = pkg / "schemas" / "publication-signal.json"
    schema_file.unlink()
    schema_file.symlink_to(target)

    _, resolved = load_chip_package(pkg)
    assert resolved["schemas/publication-signal.json@1"] == target.resolve()


# ---------------------------------------------------------------------------
# Fixtures confinement (validate_fixture_coverage & load_fixtures)
# ---------------------------------------------------------------------------


def test_fixtures_rejects_relative_traversal(tmp_path):
    outside = tmp_path / "outside"
    _write_fixture_tree(outside)
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "chip.json").write_text(
        json.dumps({"evaluation": {"fixtures": "../outside"}}), encoding="utf-8"
    )
    with pytest.raises(FixtureError, match="outside package root"):
        validate_fixture_coverage(pkg)


def test_fixtures_rejects_absolute_path(tmp_path):
    outside = tmp_path / "outside"
    _write_fixture_tree(outside)
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "chip.json").write_text(
        json.dumps({"evaluation": {"fixtures": str(outside.resolve())}}), encoding="utf-8"
    )
    with pytest.raises(FixtureError, match="relative path"):
        validate_fixture_coverage(pkg)


def test_fixtures_rejects_symlinked_fixtures_dir_escaping_root(tmp_path):
    outside = tmp_path / "outside"
    _write_fixture_tree(outside)
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "chip.json").write_text(
        json.dumps({"evaluation": {"fixtures": "fixtures/"}}), encoding="utf-8"
    )
    (pkg / "fixtures").symlink_to(outside)

    with pytest.raises(FixtureError, match="outside package root"):
        validate_fixture_coverage(pkg)


def test_load_fixtures_rejects_symlinked_fixture_file_escaping_dir(tmp_path):
    outside_file = tmp_path / "outside-fixture.json"
    outside_file.write_text(
        json.dumps({"kind": "positive", "input": {"id": "s1"}, "expected": {"ok": True}}),
        encoding="utf-8",
    )
    fixtures_dir = tmp_path / "fixtures"
    case_dir = fixtures_dir / "escape"
    case_dir.mkdir(parents=True)
    (case_dir / "fixture.json").symlink_to(outside_file)

    with pytest.raises(FixtureError, match="outside fixtures directory"):
        load_fixtures(fixtures_dir)


# ---------------------------------------------------------------------------
# Packaging confinement (package_digest, preflight, split_entrypoint, _module_is_importable)
# ---------------------------------------------------------------------------


def test_package_digest_rejects_escaping_file_symlink(tmp_path):
    outside = tmp_path / "secret.txt"
    outside.write_text("top-secret", encoding="utf-8")
    pkg = tmp_path / "pkg"
    shutil.copytree(PUB, pkg)
    (pkg / "leak.txt").symlink_to(outside)

    with pytest.raises(ChipError, match="outside package root"):
        package_digest(pkg)


def test_package_digest_rejects_escaping_dir_symlink(tmp_path):
    outside_dir = tmp_path / "outside_dir"
    outside_dir.mkdir()
    (outside_dir / "data.txt").write_text("x", encoding="utf-8")
    pkg = tmp_path / "pkg"
    shutil.copytree(PUB, pkg)
    (pkg / "linked_dir").symlink_to(outside_dir)

    with pytest.raises(ChipError, match="outside package root"):
        package_digest(pkg)


def test_package_digest_rejects_broken_escaping_symlink(tmp_path):
    pkg = tmp_path / "pkg"
    shutil.copytree(PUB, pkg)
    (pkg / "broken").symlink_to(tmp_path / "does-not-exist")

    with pytest.raises(ChipError, match="outside package root"):
        package_digest(pkg)


def test_package_digest_allows_in_package_symlink(tmp_path):
    pkg = tmp_path / "pkg"
    shutil.copytree(PUB, pkg)
    (pkg / "alias-chip.json").symlink_to(pkg / "chip.json")

    digest = package_digest(pkg)
    assert digest.startswith("sha256:")


def test_preflight_reports_failure_on_escaping_symlink(tmp_path):
    outside = tmp_path / "secret.txt"
    outside.write_text("top-secret", encoding="utf-8")
    pkg = tmp_path / "pkg"
    shutil.copytree(PUB, pkg)
    (pkg / "leak.txt").symlink_to(outside)

    report = preflight(pkg)
    assert not report.ok
    assert any(name == "digest" and not ok for name, ok, _ in report.checks)


@pytest.mark.parametrize(
    "bad_entry",
    [
        "../../evil:run",
        "../evil:run",
        "a..b:run",
        ".a:run",
        "a.:run",
        "a/b:run",
        "123:run",
        "impl.chip_impl:../evil",
        "impl.chip_impl:run:extra",
        "impl.chip_impl:a..b",
        "impl.chip_impl:123",
    ],
)
def test_split_entrypoint_rejects_traversal_and_invalid_identifiers(bad_entry):
    with pytest.raises(ManifestError):
        split_entrypoint(bad_entry)


@pytest.mark.parametrize(
    "good_entry,expected",
    [
        ("chip_impl:run", ("chip_impl", "run")),
        ("impl.chip_impl:run", ("impl.chip_impl", "run")),
        ("impl.chip_impl:Handler.run", ("impl.chip_impl", "Handler.run")),
    ],
)
def test_split_entrypoint_accepts_valid_identifiers(good_entry, expected):
    assert split_entrypoint(good_entry) == expected


@pytest.mark.parametrize("bad_module", ["../../evil", "a..b", ".leading", "a/b", ""])
def test_module_is_importable_rejects_invalid_module(tmp_path, bad_module):
    with pytest.raises(ManifestError):
        _module_is_importable(tmp_path, bad_module)


def test_module_is_importable_rejects_symlinked_module_escaping_root(tmp_path):
    outside = tmp_path / "evil.py"
    outside.write_text("def run(): pass\n", encoding="utf-8")
    pkg = tmp_path / "pkg"
    (pkg / "impl").mkdir(parents=True)
    (pkg / "impl" / "chip_impl.py").symlink_to(outside)

    with pytest.raises(ManifestError, match="outside package root"):
        _module_is_importable(pkg, "impl.chip_impl")


def test_preflight_rejects_traversal_entrypoint(tmp_path):
    pkg = tmp_path / "pkg"
    shutil.copytree(PUB, pkg)
    manifest_path = pkg / "chip.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    data["implementation"]["entrypoint"] = "../../evil:run"
    manifest_path.write_text(json.dumps(data), encoding="utf-8")

    report = preflight(pkg)
    assert not report.ok
    assert [name for name, ok, _ in report.checks if not ok] == ["entrypoint"]
