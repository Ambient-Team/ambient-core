"""Trial-balance catalog data options use string account fields and decimal amounts."""

from __future__ import annotations

import types

import pytest

from tests.catalog_script_loader import load_generate_reference_catalog

STRING_ACCOUNT_FIELDS = frozenset({"account_code", "account_name"})
DECIMAL_AMOUNT_FIELDS = frozenset({"debit_balance", "credit_balance"})
AMOUNT_TYPES = frozenset({"decimal", "currency"})


@pytest.fixture(scope="module")
def gen() -> types.ModuleType:
    return load_generate_reference_catalog()


def _field_type_map(option: dict) -> dict[str, str]:
    out: dict[str, str] = {}
    for field in option.get("fields") or []:
        if isinstance(field, dict) and field.get("name"):
            out[str(field["name"])] = str(field.get("type") or "")
    return out


def test_all_trial_balance_options_have_expected_field_types(gen: types.ModuleType) -> None:
    _metrics, data_options, *_ = gen.load_catalog()
    trial_keys = sorted(k for k in data_options if k.endswith("-trial-balance"))
    assert trial_keys, "expected at least one *-trial-balance data option in merged catalog"

    for key in trial_keys:
        types_by_name = _field_type_map(data_options[key])
        for name in STRING_ACCOUNT_FIELDS:
            assert name in types_by_name, f"{key} missing field {name}"
            assert types_by_name[name] == "string", f"{key}.{name} should be string, got {types_by_name[name]!r}"
        for name in DECIMAL_AMOUNT_FIELDS:
            assert name in types_by_name, f"{key} missing field {name}"
            ftype = types_by_name[name]
            assert ftype in AMOUNT_TYPES, f"{key}.{name} should be decimal amount, got {ftype!r}"

        for fname, ftype in types_by_name.items():
            if fname in STRING_ACCOUNT_FIELDS:
                assert (
                    ftype == "string"
                ), f"{key}.{fname} must not be numeric/id type (got {ftype!r})"
            if fname in DECIMAL_AMOUNT_FIELDS:
                assert ftype in AMOUNT_TYPES, f"{key}.{fname} must be amount type (got {ftype!r})"