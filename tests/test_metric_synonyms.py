"""Synonym resolution and uniqueness for catalog metrics."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from ambient_contracts.manifest_models import parse_catalog_manifest
from ambient_contracts.metric_synonyms import (
    build_synonym_index,
    merge_also_known_as,
    normalize_synonym,
    resolve_metric_by_name,
    validate_synonyms_globally,
)

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "catalog" / "manifest.json"


@pytest.fixture(scope="module")
def metrics_index() -> dict:
    if not MANIFEST.is_file():
        pytest.skip("manifest.json missing; run ambient-catalog-generate")
    doc = json.loads(MANIFEST.read_text(encoding="utf-8"))
    by_key = {m["catalogMetricKey"]: m for m in doc.get("metrics") or []}
    return by_key


def test_synonym_index_unique(metrics_index: dict) -> None:
    validate_synonyms_globally(metrics_index)


def test_resolve_cfo_synonym(metrics_index: dict) -> None:
    key = resolve_metric_by_name(metrics_index, "CFO", industry="Healthcare")
    assert key
    assert key.endswith(".operating_cash_flow")


def test_manifest_resolve_by_label() -> None:
    if not MANIFEST.is_file():
        pytest.skip("manifest.json missing")
    manifest = parse_catalog_manifest(json.loads(MANIFEST.read_text(encoding="utf-8")))
    found = manifest.resolve_metric_by_label(
        "days sales outstanding", industry="Healthcare"
    )
    assert found is not None
    assert found.catalog_metric_key.endswith(".dso")


def test_check_metric_synonyms_script() -> None:
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_metric_synonyms.py")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_normalize_synonym_collapses_whitespace() -> None:
    assert normalize_synonym("  Days   Sales  ") == "days sales"


def test_merge_also_known_as_fallback_to_name() -> None:
    assert merge_also_known_as({"name": "Revenue"}, "pack.core.rev", None) == [
        "Revenue"
    ]


def test_merge_also_known_as_merges_explicit_and_overlay() -> None:
    overlay = {
        "byBenchmarkKey": {"revenue": ["Top line"]},
        "byCatalogKey": {"pack.core.rev": ["Catalog alias"]},
    }
    merged = merge_also_known_as(
        {
            "name": "Revenue",
            "benchmarkKey": "revenue",
            "alsoKnownAs": ["Sales"],
        },
        "pack.core.rev",
        overlay,
    )
    assert merged == ["Sales", "Top line", "Catalog alias"]


def test_build_synonym_index_duplicate_raises() -> None:
    metrics = {
        "a.core.one": {"industry": "Retail", "alsoKnownAs": ["dup label"]},
        "a.core.two": {"industry": "Retail", "alsoKnownAs": ["dup label"]},
    }
    with pytest.raises(ValueError, match="maps to both"):
        build_synonym_index(metrics, industry="Retail")


def test_build_synonym_index_skips_bad_alias_lists() -> None:
    metrics = {
        "a.core.one": {"industry": "Retail", "alsoKnownAs": "not-a-list"},
        "b.core.two": {"industry": "Retail", "alsoKnownAs": ["", "  "]},
    }
    assert build_synonym_index(metrics, industry="Retail") == {}


def test_resolve_metric_by_name_slug_and_name_paths() -> None:
    metrics = {
        "Healthcare.core.dso": {
            "industry": "Healthcare",
            "name": "Days Sales Outstanding",
        },
    }
    assert resolve_metric_by_name(metrics, "dso", industry="Healthcare") == (
        "Healthcare.core.dso"
    )
    assert resolve_metric_by_name(
        metrics, "days sales outstanding", industry="Healthcare"
    ) == "Healthcare.core.dso"
    assert resolve_metric_by_name(metrics, "   ", industry="Healthcare") is None


def test_resolve_metric_by_name_without_industry_scans_packs() -> None:
    metrics = {
        "Healthcare.core.ocf": {
            "industry": "Healthcare",
            "alsoKnownAs": ["CFO"],
            "name": "Operating Cash Flow",
        },
    }
    assert resolve_metric_by_name(metrics, "CFO") == "Healthcare.core.ocf"