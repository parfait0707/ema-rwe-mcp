"""Monthly catalogue snapshots: built from one refresh's four exports, verified before use (plan stage 1)."""

import gzip
import json

import pytest

from ema_rwe.domain import RWEError
from ema_rwe.snapshot import build_snapshot, sha256_file, snapshot_exports, verify_snapshot
from ema_rwe.storage import Repository, refresh_from_bundle


@pytest.fixture
def exports(tmp_path, csv_file):
    """The four exports of refresh 20261101. Types overlap, so two typed exports (and a typed and the full
    export) may be byte-identical: claims equals the full export and ehr equals registry here."""
    root = tmp_path / "imports"
    (root / "studies").mkdir(parents=True)
    (root / "source_type").mkdir()
    lines = csv_file.read_text(encoding="utf-8-sig").splitlines()
    for folder, kind, body in [
        ("studies", "all", lines),
        ("source_type", "claims", lines),
        ("source_type", "ehr", lines[:2]),
        ("source_type", "registry", lines[:2]),
    ]:
        (root / folder / f"20261101_{kind}_export-data.csv").write_text("\n".join(body), encoding="utf-8")
    return root


def test_snapshot_is_built_from_the_four_exports_of_one_refresh(exports, tmp_path):
    manifest = build_snapshot(exports, "20261101", tmp_path / "out", None)
    assert [e["kind"] for e in manifest["exports"]] == ["studies", "claims", "ehr", "registry"]
    # Byte-identical exports of different kinds each report their own row count
    rows = {e["kind"]: e["rows"] for e in manifest["exports"]}
    assert rows["studies"] == rows["claims"] > rows["ehr"] == rows["registry"] > 0
    assert (
        manifest["studies_total"] == Repository(tmp_path / "out" / manifest["database"]["name"]).study_count()
    )
    assert json.loads((tmp_path / "out" / "manifest.json").read_text()) == manifest
    # The snapshot replaces an older catalogue through the same path as the bundled database
    unpacked = verify_snapshot(
        manifest, tmp_path / "out" / manifest["compressed"]["name"], tmp_path / "x.sqlite3"
    )
    user = tmp_path / "user.sqlite3"
    Repository(user)
    assert refresh_from_bundle(unpacked, user) is True
    assert Repository(user).study_count() == manifest["studies_total"]


def test_a_refresh_missing_a_kind_or_mixing_dates_is_refused(exports):
    (exports / "source_type" / "20261101_registry_export-data.csv").rename(
        exports / "source_type" / "20261001_registry_export-data.csv"
    )
    with pytest.raises(RWEError, match="registry: 0 files"):
        snapshot_exports(exports, "20261101")


def test_a_tampered_or_foreign_snapshot_is_refused_and_left_unpacked_nowhere(exports, tmp_path):
    manifest = build_snapshot(exports, "20261101", tmp_path / "out", None)
    packed = tmp_path / "out" / manifest["compressed"]["name"]
    target = tmp_path / "unpacked.sqlite3"
    with pytest.raises(RWEError, match="schema"):
        verify_snapshot(dict(manifest, schema_version=manifest["schema_version"] + 1), packed, target)
    bad = tmp_path / "bad.gz"
    bad.write_bytes(gzip.compress(b"not a database"))
    with pytest.raises(RWEError, match="checksum"):
        verify_snapshot(manifest, bad, target)
    forged = dict(
        manifest,
        compressed=dict(manifest["compressed"], sha256=sha256_file(bad)),
    )
    with pytest.raises(RWEError, match="checksum"):
        verify_snapshot(forged, bad, target)
    assert not target.exists()
    with pytest.raises(RWEError, match="lacks"):
        verify_snapshot({k: v for k, v in manifest.items() if k != "compressed"}, packed, target)


def test_the_manifest_counts_observations_of_the_snapshot_studies_only(exports, tmp_path):
    """Observations merged for studies outside the snapshot's exports are not counted."""
    observations = tmp_path / "observations.sqlite3"
    repo = Repository(observations)
    repo.observe("123", protocol_found=True, exposures=[{"term": "apixaban", "source": "catalogue_text"}])
    repo.observe("456", protocol_found=True)  # checked, no medicines found
    repo.observe("999999", protocol_found=True, exposures=[{"term": "x", "source": "catalogue_text"}])
    manifest = build_snapshot(exports, "20261101", tmp_path / "out", observations)
    assert manifest["observed_studies"] == 2 and manifest["backfilled_studies"] == 1


def test_the_script_verifies_a_downloaded_snapshot_folder(exports, tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "scripts" / "build_catalogue_snapshot.py"
    manifest = build_snapshot(exports, "20261101", tmp_path / "out", None)
    ok = subprocess.run(
        [sys.executable, script, "--verify", tmp_path / "out"], capture_output=True, text=True, check=False
    )
    assert ok.returncode == 0 and json.loads(ok.stdout)["verified"] == "20261101"
    broken = dict(manifest)
    del broken["studies_total"]
    (tmp_path / "out" / "manifest.json").write_text(json.dumps(broken))
    bad = subprocess.run(
        [sys.executable, script, "--verify", tmp_path / "out"], capture_output=True, text=True, check=False
    )
    assert bad.returncode == 1 and "SNAPSHOT_INVALID" in bad.stderr


def test_the_script_keeps_the_verified_database_for_an_application_release(exports, tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "scripts" / "build_catalogue_snapshot.py"
    manifest = build_snapshot(exports, "20261101", tmp_path / "out", None)
    bundled = tmp_path / "data" / "ema.sqlite3"
    bundled.parent.mkdir()
    bundled.write_bytes(b"the previous bundled catalogue")
    kept = subprocess.run(
        [sys.executable, script, "--verify", tmp_path / "out", "--unpack-to", bundled],
        capture_output=True,
        text=True,
        check=False,
    )
    assert kept.returncode == 0 and json.loads(kept.stdout)["unpacked_to"] == str(bundled)
    assert json.loads(kept.stdout)["prebuilt_facts_dropped"] == 0  # no facts: the file stays as published
    # The bundled catalogue is now the published snapshot itself, and nothing else is left beside it
    assert sha256_file(bundled) == manifest["database"]["sha256"]
    assert [p.name for p in bundled.parent.iterdir()] == ["ema.sqlite3"]
    assert Repository(bundled).study_count() == manifest["studies_total"]
    # A snapshot that fails verification replaces nothing
    before = bundled.read_bytes()
    packed = tmp_path / "out" / manifest["compressed"]["name"]
    packed.write_bytes(packed.read_bytes()[:-50])
    refused = subprocess.run(
        [sys.executable, script, "--verify", tmp_path / "out", "--unpack-to", bundled],
        capture_output=True,
        text=True,
        check=False,
    )
    assert refused.returncode == 1 and bundled.read_bytes() == before
    alone = subprocess.run(
        [sys.executable, script, "--unpack-to", bundled], capture_output=True, text=True, check=False
    )
    assert alone.returncode == 2  # --unpack-to without --verify


def test_a_built_snapshot_is_held_back_when_the_extraction_reference_fails(exports, tmp_path):
    """The monthly build runs the extraction reference on the new catalogue (spec v1.20). The fixture
    catalogue lacks the reference studies, so the build says not to publish; the files stay as hashed."""
    import subprocess
    import sys
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "scripts" / "build_catalogue_snapshot.py"
    build = [sys.executable, script, "20261101", "--import-dir", exports, "--observations-from", "none"]
    held = subprocess.run([*build, "--out", tmp_path / "held"], capture_output=True, text=True, check=False)
    assert held.returncode == 1 and "do not publish the snapshot" in held.stderr
    assert "not in the catalogue as a non-interventional study" in held.stderr
    manifest = json.loads(held.stdout)  # stdout is the manifest alone
    database = tmp_path / "held" / manifest["database"]["name"]
    assert sha256_file(database) == manifest["database"]["sha256"]
    skipped = subprocess.run(
        [*build, "--out", tmp_path / "skipped", "--skip-gold"], capture_output=True, text=True, check=False
    )
    assert skipped.returncode == 0 and "extraction reference" not in skipped.stderr


def test_unpacking_into_a_missing_folder_is_refused_as_json(exports, tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "scripts" / "build_catalogue_snapshot.py"
    build_snapshot(exports, "20261101", tmp_path / "out", None)
    missing = tmp_path / "nowhere" / "ema.sqlite3"
    refused = subprocess.run(
        [sys.executable, script, "--verify", tmp_path / "out", "--unpack-to", missing],
        capture_output=True,
        text=True,
        check=False,
    )
    assert refused.returncode == 1 and "Traceback" not in refused.stderr
    assert json.loads(refused.stderr)["error"]["code"] == "SNAPSHOT_INVALID"
    assert not missing.parent.exists()


def test_a_snapshot_carries_the_distributed_facts_of_its_studies(exports, tmp_path):
    """--facts-from: the export-facts database's rows for the snapshot's studies travel; the count is recorded."""
    from test_evidence_store import row

    facts = Repository(tmp_path / "facts.sqlite3")
    facts.replace_prebuilt_facts({"123", "999999"}, [row("a"), row("b"), row("c", study_id="999999")])
    manifest = build_snapshot(exports, "20261101", tmp_path / "out", None, tmp_path / "facts.sqlite3")
    database = Repository(tmp_path / "out" / manifest["database"]["name"])
    assert manifest["prebuilt_facts"] == 2
    assert [(r["study_id"], r["value"]) for r in database.prebuilt_facts()] == [("123", "a"), ("123", "b")]
    assert build_snapshot(exports, "20261101", tmp_path / "plain", None)["prebuilt_facts"] == 0
    with pytest.raises(RWEError, match="No facts database"):
        build_snapshot(exports, "20261101", tmp_path / "missing", None, tmp_path / "nowhere.sqlite3")


def test_unpacking_for_a_release_drops_the_distributed_facts(exports, tmp_path):
    """--unpack-to keeps the verified catalogue without prebuilt_facts, which would take the bundled database
    over GitHub's 100 MB per file; a newer bundle without the table leaves a user's facts alone (spec v1.36)."""
    import subprocess
    import sys
    from pathlib import Path

    from test_evidence_store import row

    from ema_rwe.storage import latest_import, prebuilt_fact_count

    script = Path(__file__).resolve().parents[1] / "scripts" / "build_catalogue_snapshot.py"
    facts = Repository(tmp_path / "facts.sqlite3")
    facts.replace_prebuilt_facts({"123"}, [row("a"), row("b")])
    manifest = build_snapshot(exports, "20261101", tmp_path / "out", None, tmp_path / "facts.sqlite3")
    bundled = tmp_path / "data" / "ema.sqlite3"
    bundled.parent.mkdir()
    kept = subprocess.run(
        [sys.executable, script, "--verify", tmp_path / "out", "--unpack-to", bundled],
        capture_output=True,
        text=True,
        check=False,
    )
    assert kept.returncode == 0 and json.loads(kept.stdout)["prebuilt_facts_dropped"] == 2
    assert [p.name for p in bundled.parent.iterdir()] == ["ema.sqlite3"]
    assert Repository(bundled).study_count() == manifest["studies_total"]
    assert prebuilt_fact_count(bundled) == 0 and Repository(bundled).prebuilt_facts() == []
    # A user's database of the same exports that holds the facts keeps them through a refresh from this bundle
    user = tmp_path / "user.sqlite3"
    user.write_bytes(
        verify_snapshot(
            manifest, tmp_path / "out" / manifest["compressed"]["name"], tmp_path / "u.sqlite3"
        ).read_bytes()
    )
    assert latest_import(user) == latest_import(bundled) and prebuilt_fact_count(user) == 2
    assert refresh_from_bundle(bundled, user) is False and prebuilt_fact_count(user) == 2
    assert refresh_from_bundle(bundled, user, same_import=True) is True and prebuilt_fact_count(user) == 2
