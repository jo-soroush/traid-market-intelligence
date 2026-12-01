"""Slice 6 acceptance: structural identity, never mapping or equivalence authority."""
import ast
from collections import OrderedDict, UserDict
from copy import deepcopy
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from decimal import Decimal, localcontext
from enum import StrEnum, IntEnum, IntFlag
import json
import os
from pathlib import Path
import subprocess
import sys
from types import MappingProxyType
from zoneinfo import ZoneInfo

import pytest
from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError
from pydantic_core import TzInfo

import traid.fusion as fusion
import traid.fusion.methodology_identity as module
from traid.fusion.methodology_identity import (
    ConfigEntry, ConfigField, ConfigRecord, Methodology, NamedDigest, methodology_id,
)
from traid.fusion.serialization import id_json, id_digest, Unordered

ROOT = Path(__file__).resolve().parents[1]
MODELS = (Methodology, ConfigEntry, ConfigRecord, ConfigField, NamedDigest)
QT = "QUALITY_THRESHOLDS_NOT_EXPOSED"
QV = "QUALITY_POLICY_VERSION_NOT_EXPOSED"


def projections():
    def base(engine, config, quality, codes):
        return dict(mapping_id=None, engine_version=engine, schema_version="1.0", config=config,
                    rule_digests={}, quality_policy_version=quality, hidden_input_codes=codes)
    cfg = dict(atr_period=2, base_asset="BTC", funding_lookback_hours=24, momentum_lookbacks=(1, 3),
               quote_currency="USD", session_start=None, volatility_period=3)
    v = {"M1": base("c09-derivatives-1", cfg, "c09-hourly-freshness-1", ())}
    for k in ("M2", "M3", "M4", "M5"):
        v[k] = deepcopy(v["M1"])
    v["M2"]["config"]["atr_period"] = 3
    v["M3"]["mapping_id"] = "fixture-mapping-1"
    v["M4"]["hidden_input_codes"] = (QT,)
    del v["M5"]["config"]["session_start"]
    orders = tuple(dict(quantity=Decimal(q), side=s) for q, s in (("1.50", "BUY"), ("1.50", "BUY"), ("2", "SELL")))
    v["M6"] = base("c07-liquidity-1", dict(bands_bps=(Decimal("10"), Decimal("25.5")),
                   base_asset="BTC", orders=orders, quote_currency="USD"), "c05-policy-1", (QT,))
    for k in ("M6a", "M6b", "M6c"):
        v[k] = deepcopy(v["M6"])
    v["M6a"]["config"]["bands_bps"] = (Decimal("10.00"), Decimal("25.50"))
    v["M6a"]["config"]["orders"] = tuple(dict(quantity=Decimal(q), side=s) for q, s in
                                                (("1.5", "BUY"), ("1.5", "BUY"), ("2.000", "SELL")))
    v["M6b"]["config"]["orders"] = (orders[2], orders[0], orders[1])
    v["M6c"]["config"]["orders"] = (orders[0], orders[2])
    v["M7"] = base("c08-trade-flow-1", dict(base_asset="BTC", late_tolerance=timedelta(seconds=5),
                   session_start=datetime(2026, 1, 1, tzinfo=timezone.utc), window=timedelta(hours=1)), None, (QV, QT))
    for k in ("M7a", "M7b"):
        v[k] = deepcopy(v["M7"])
    v["M7a"]["config"].update(window=timedelta(minutes=60),
                              session_start=datetime(2026, 1, 1, 1, tzinfo=timezone(timedelta(hours=1))))
    v["M7b"].update(quality_policy_version="c05-policy-1", hidden_input_codes=(QT,))
    v["M8"] = base("c10-market-state-1", {}, None, (QV, QT))
    v["M8"]["rule_digests"] = {"rules": dict(algorithm="sha256-canonical-rules-v1", digest="c" * 64)}
    for k in ("M8a", "M8b"):
        v[k] = deepcopy(v["M8"])
    v["M8a"]["rule_digests"]["rules"]["digest"] = "d" * 64
    v["M8b"]["hidden_input_codes"] = ()
    return v


def construction(name="M1"):
    p = deepcopy(projections()[name])
    entries = []
    for key, value in sorted(p["config"].items()):
        if type(value) is tuple and value and type(value[0]) is dict:
            value = tuple({"fields": tuple({"name": k, "value": v} for k, v in sorted(item.items()))} for item in value)
        entries.append({"name": key, "value": value})
    p["config"] = tuple(entries)
    p["rule_digests"] = tuple({"name": k, **v} for k, v in sorted(p["rule_digests"].items()))
    return p


def with_value(value):
    return construction() | {"config": ({"name": "value", "value": value},)}


def exact_tree(actual, expected):
    assert type(actual) is type(expected)
    if type(expected) is dict:
        assert actual.keys() == expected.keys()
        for key in expected:
            exact_tree(actual[key], expected[key])
    elif type(expected) is tuple:
        assert len(actual) == len(expected)
        for a, b in zip(actual, expected):
            exact_tree(a, b)
    else:
        assert actual == expected


# Literal fixtures copied from approved v3.8 §25.14, not computed by the implementation.
PINNED_IDS = {'M1': 'mt1:44de4c476da4631e0eaca61eebcfbfe783f5fa40b28f855d5159b2b5ea8e3a1f', 'M2': 'mt1:d172ac27a95b245ad395f4bf3eb8f239d748d45ca6783277fca3e7109c818579', 'M3': 'mt1:f9a7218e9af27711c5560b360760ff673ed78cd746cab1b03f08b6758f55bea6', 'M4': 'mt1:f9590aa74851f52c7d4a8311a8d828a49c62e600d64cea8e7bfbd4d829a09639', 'M5': 'mt1:aac008661859b6ef5b3b884d87450118c38d43c6bd8c19524559c56f8cd31482', 'M6': 'mt1:f41685b45d062dd460c8e8450f28f82cd29d84c000ef698acc8ac876c2dfcf74', 'M6a': 'mt1:f41685b45d062dd460c8e8450f28f82cd29d84c000ef698acc8ac876c2dfcf74', 'M6b': 'mt1:3ba20733e4150c21aa2ce57817228754d6e6c6606ea74e507282afec825f803b', 'M6c': 'mt1:62982af385acdf57512e6d228c55aab46fbc5b489f2eade286e97c6855d20690', 'M7': 'mt1:0f66d22ab2195b0c8c7d4a484071e28102cc1ff10072909479fb3b002f7116d1', 'M7a': 'mt1:0f66d22ab2195b0c8c7d4a484071e28102cc1ff10072909479fb3b002f7116d1', 'M7b': 'mt1:1e24ee565ce50a191e9c809e4b3bc012135b8956af7f177b132556b3f25f332d', 'M8': 'mt1:e621823b29f68985eebd60fda7b2e4341b7e14c375551cb8cd2827bb0598fdac', 'M8a': 'mt1:32966b90aa40463df997a6d033f2bcac0faea58af6c114eb3f6b860c8a5f6913', 'M8b': 'mt1:32fd1b43dfa5c61d5f65f97960bbe97b99475b9968ce647b4aaad0b2a652924c'}
PINNED_JSON = {'M1': '{"$":"map","v":[["config",{"$":"map","v":[["atr_period",{"$":"int","v":"2"}],["base_asset","BTC"],["funding_lookback_hours",{"$":"int","v":"24"}],["momentum_lookbacks",{"$":"seq","v":[{"$":"int","v":"1"},{"$":"int","v":"3"}]}],["quote_currency","USD"],["session_start",null],["volatility_period",{"$":"int","v":"3"}]]}],["engine_version","c09-derivatives-1"],["hidden_input_codes",{"$":"seq","v":[]}],["mapping_id",null],["quality_policy_version","c09-hourly-freshness-1"],["rule_digests",{"$":"map","v":[]}],["schema_version","1.0"]]}', 'M2': '{"$":"map","v":[["config",{"$":"map","v":[["atr_period",{"$":"int","v":"3"}],["base_asset","BTC"],["funding_lookback_hours",{"$":"int","v":"24"}],["momentum_lookbacks",{"$":"seq","v":[{"$":"int","v":"1"},{"$":"int","v":"3"}]}],["quote_currency","USD"],["session_start",null],["volatility_period",{"$":"int","v":"3"}]]}],["engine_version","c09-derivatives-1"],["hidden_input_codes",{"$":"seq","v":[]}],["mapping_id",null],["quality_policy_version","c09-hourly-freshness-1"],["rule_digests",{"$":"map","v":[]}],["schema_version","1.0"]]}', 'M3': '{"$":"map","v":[["config",{"$":"map","v":[["atr_period",{"$":"int","v":"2"}],["base_asset","BTC"],["funding_lookback_hours",{"$":"int","v":"24"}],["momentum_lookbacks",{"$":"seq","v":[{"$":"int","v":"1"},{"$":"int","v":"3"}]}],["quote_currency","USD"],["session_start",null],["volatility_period",{"$":"int","v":"3"}]]}],["engine_version","c09-derivatives-1"],["hidden_input_codes",{"$":"seq","v":[]}],["mapping_id","fixture-mapping-1"],["quality_policy_version","c09-hourly-freshness-1"],["rule_digests",{"$":"map","v":[]}],["schema_version","1.0"]]}', 'M4': '{"$":"map","v":[["config",{"$":"map","v":[["atr_period",{"$":"int","v":"2"}],["base_asset","BTC"],["funding_lookback_hours",{"$":"int","v":"24"}],["momentum_lookbacks",{"$":"seq","v":[{"$":"int","v":"1"},{"$":"int","v":"3"}]}],["quote_currency","USD"],["session_start",null],["volatility_period",{"$":"int","v":"3"}]]}],["engine_version","c09-derivatives-1"],["hidden_input_codes",{"$":"seq","v":["QUALITY_THRESHOLDS_NOT_EXPOSED"]}],["mapping_id",null],["quality_policy_version","c09-hourly-freshness-1"],["rule_digests",{"$":"map","v":[]}],["schema_version","1.0"]]}', 'M5': '{"$":"map","v":[["config",{"$":"map","v":[["atr_period",{"$":"int","v":"2"}],["base_asset","BTC"],["funding_lookback_hours",{"$":"int","v":"24"}],["momentum_lookbacks",{"$":"seq","v":[{"$":"int","v":"1"},{"$":"int","v":"3"}]}],["quote_currency","USD"],["volatility_period",{"$":"int","v":"3"}]]}],["engine_version","c09-derivatives-1"],["hidden_input_codes",{"$":"seq","v":[]}],["mapping_id",null],["quality_policy_version","c09-hourly-freshness-1"],["rule_digests",{"$":"map","v":[]}],["schema_version","1.0"]]}', 'M6': '{"$":"map","v":[["config",{"$":"map","v":[["bands_bps",{"$":"seq","v":[{"$":"dec","v":"1e1"},{"$":"dec","v":"255e-1"}]}],["base_asset","BTC"],["orders",{"$":"seq","v":[{"$":"map","v":[["quantity",{"$":"dec","v":"15e-1"}],["side","BUY"]]},{"$":"map","v":[["quantity",{"$":"dec","v":"15e-1"}],["side","BUY"]]},{"$":"map","v":[["quantity",{"$":"dec","v":"2e0"}],["side","SELL"]]}]}],["quote_currency","USD"]]}],["engine_version","c07-liquidity-1"],["hidden_input_codes",{"$":"seq","v":["QUALITY_THRESHOLDS_NOT_EXPOSED"]}],["mapping_id",null],["quality_policy_version","c05-policy-1"],["rule_digests",{"$":"map","v":[]}],["schema_version","1.0"]]}', 'M6b': '{"$":"map","v":[["config",{"$":"map","v":[["bands_bps",{"$":"seq","v":[{"$":"dec","v":"1e1"},{"$":"dec","v":"255e-1"}]}],["base_asset","BTC"],["orders",{"$":"seq","v":[{"$":"map","v":[["quantity",{"$":"dec","v":"2e0"}],["side","SELL"]]},{"$":"map","v":[["quantity",{"$":"dec","v":"15e-1"}],["side","BUY"]]},{"$":"map","v":[["quantity",{"$":"dec","v":"15e-1"}],["side","BUY"]]}]}],["quote_currency","USD"]]}],["engine_version","c07-liquidity-1"],["hidden_input_codes",{"$":"seq","v":["QUALITY_THRESHOLDS_NOT_EXPOSED"]}],["mapping_id",null],["quality_policy_version","c05-policy-1"],["rule_digests",{"$":"map","v":[]}],["schema_version","1.0"]]}', 'M6c': '{"$":"map","v":[["config",{"$":"map","v":[["bands_bps",{"$":"seq","v":[{"$":"dec","v":"1e1"},{"$":"dec","v":"255e-1"}]}],["base_asset","BTC"],["orders",{"$":"seq","v":[{"$":"map","v":[["quantity",{"$":"dec","v":"15e-1"}],["side","BUY"]]},{"$":"map","v":[["quantity",{"$":"dec","v":"2e0"}],["side","SELL"]]}]}],["quote_currency","USD"]]}],["engine_version","c07-liquidity-1"],["hidden_input_codes",{"$":"seq","v":["QUALITY_THRESHOLDS_NOT_EXPOSED"]}],["mapping_id",null],["quality_policy_version","c05-policy-1"],["rule_digests",{"$":"map","v":[]}],["schema_version","1.0"]]}', 'M7': '{"$":"map","v":[["config",{"$":"map","v":[["base_asset","BTC"],["late_tolerance",{"$":"td","v":"5000000"}],["session_start",{"$":"dt","v":"2026-01-01T00:00:00.000000Z"}],["window",{"$":"td","v":"3600000000"}]]}],["engine_version","c08-trade-flow-1"],["hidden_input_codes",{"$":"seq","v":["QUALITY_POLICY_VERSION_NOT_EXPOSED","QUALITY_THRESHOLDS_NOT_EXPOSED"]}],["mapping_id",null],["quality_policy_version",null],["rule_digests",{"$":"map","v":[]}],["schema_version","1.0"]]}', 'M7b': '{"$":"map","v":[["config",{"$":"map","v":[["base_asset","BTC"],["late_tolerance",{"$":"td","v":"5000000"}],["session_start",{"$":"dt","v":"2026-01-01T00:00:00.000000Z"}],["window",{"$":"td","v":"3600000000"}]]}],["engine_version","c08-trade-flow-1"],["hidden_input_codes",{"$":"seq","v":["QUALITY_THRESHOLDS_NOT_EXPOSED"]}],["mapping_id",null],["quality_policy_version","c05-policy-1"],["rule_digests",{"$":"map","v":[]}],["schema_version","1.0"]]}', 'M8': '{"$":"map","v":[["config",{"$":"map","v":[]}],["engine_version","c10-market-state-1"],["hidden_input_codes",{"$":"seq","v":["QUALITY_POLICY_VERSION_NOT_EXPOSED","QUALITY_THRESHOLDS_NOT_EXPOSED"]}],["mapping_id",null],["quality_policy_version",null],["rule_digests",{"$":"map","v":[["rules",{"$":"map","v":[["algorithm","sha256-canonical-rules-v1"],["digest","cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"]]}]]}],["schema_version","1.0"]]}', 'M8a': '{"$":"map","v":[["config",{"$":"map","v":[]}],["engine_version","c10-market-state-1"],["hidden_input_codes",{"$":"seq","v":["QUALITY_POLICY_VERSION_NOT_EXPOSED","QUALITY_THRESHOLDS_NOT_EXPOSED"]}],["mapping_id",null],["quality_policy_version",null],["rule_digests",{"$":"map","v":[["rules",{"$":"map","v":[["algorithm","sha256-canonical-rules-v1"],["digest","dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"]]}]]}],["schema_version","1.0"]]}', 'M8b': '{"$":"map","v":[["config",{"$":"map","v":[]}],["engine_version","c10-market-state-1"],["hidden_input_codes",{"$":"seq","v":[]}],["mapping_id",null],["quality_policy_version",null],["rule_digests",{"$":"map","v":[["rules",{"$":"map","v":[["algorithm","sha256-canonical-rules-v1"],["digest","cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"]]}]]}],["schema_version","1.0"]]}'}


@pytest.mark.parametrize("name", tuple(projections()))
def test_all_pinned_vectors_and_complete_json(name):
    expected_json = PINNED_JSON[{"M6a": "M6", "M7a": "M7"}.get(name, name)]
    assert id_json(projections()[name]) == expected_json
    assert "mt1:" + id_digest("c15.mt.v1", projections()[name]) == PINNED_IDS[name]
    assert methodology_id(construction(name)) == PINNED_IDS[name]
    assert methodology_id(Methodology(**construction(name))) == PINNED_IDS[name]
    assert len(set(PINNED_IDS.values())) == 13


@pytest.mark.parametrize("name", ("M1", "M6", "M7", "M8"))
def test_projection_capture_without_model_dump(monkeypatch, name):
    checked = Methodology(**construction(name))
    expected = projections()[name]
    calls = []
    real = module.id_digest
    def spy(tag, value):
        calls.append((tag, value))
        assert tag == "c15.mt.v1"
        exact_tree(value, expected)
        return real(tag, value)
    def forbidden(*args, **kwargs):
        raise AssertionError("automatic dumping is forbidden")
    for cls in (*MODELS, BaseModel):
        monkeypatch.setattr(cls, "model_dump", forbidden)
        monkeypatch.setattr(cls, "model_dump_json", forbidden)
    monkeypatch.setattr(module, "id_digest", spy)
    assert methodology_id(checked) == PINNED_IDS[name]
    assert len(calls) == 1
    assert checked.model_copy(deep=True) == checked
    assert Methodology.model_construct(**construction(name)) == checked
    object.__setattr__(checked, "engine_version", False)
    with pytest.raises(ValidationError):
        methodology_id(checked)
    assert len(calls) == 1


def test_source_forbids_dump_and_serializer_access():
    tree = ast.parse(Path(module.__file__).read_text())
    forbidden = {"model_dump", "model_dump_json", "__pydantic_serializer__", "TypeAdapter",
                 "dump_python", "dump_json", "to_python", "to_json"}
    assert not {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)} & forbidden
    assert not {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} & forbidden
    assert not {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)} & forbidden


class DictChild(dict):
    pass


class TupleChild(tuple):
    pass


class StringChild(str):
    pass


class IntChild(int):
    pass


class DecimalChild(Decimal):
    pass


class DatetimeChild(datetime):
    pass


class DurationChild(timedelta):
    pass


class S(StrEnum):
    VALUE = "VALUE"


class I(IntEnum):
    VALUE = 1


class F(IntFlag):
    VALUE = 1


MODEL_INPUTS = (
    (Methodology, construction()), (ConfigEntry, {"name": "x", "value": 1}),
    (ConfigRecord, {"fields": ({"name": "x", "value": 1},)}),
    (ConfigField, {"name": "x", "value": 1}),
    (NamedDigest, {"name": "x", "algorithm": "sha256", "digest": "a" * 64}),
)


@pytest.mark.parametrize("cls,raw", MODEL_INPUTS)
@pytest.mark.parametrize("factory", (DictChild, OrderedDict, UserDict, MappingProxyType))
def test_exact_dictionary_admission_every_model(cls, raw, factory):
    with pytest.raises(ValidationError):
        cls.model_validate(factory(raw))


@pytest.mark.parametrize("cls,raw", MODEL_INPUTS)
@pytest.mark.parametrize("extra_field", (False, True))
def test_exact_model_admission_every_model(monkeypatch, cls, raw, extra_field):
    namespace = {"__annotations__": {"audit_marker": str}, "audit_marker": "extra"} if extra_field else {}
    child = type("Child", (cls,), namespace)
    instance = child(**raw)
    with pytest.raises(ValidationError):
        cls.model_validate(instance)
    surround = {
        Methodology: lambda value: value,
        ConfigEntry: lambda value: construction() | {"config": (value,)},
        ConfigRecord: lambda value: with_value((value,)),
        ConfigField: lambda value: with_value(({"fields": (value,)},)),
        NamedDigest: lambda value: construction() | {"rule_digests": (value,)},
    }
    calls = []
    monkeypatch.setattr(module, "id_digest", lambda *args: calls.append(args))
    with pytest.raises(ValidationError):
        methodology_id(surround[cls](instance))
    assert calls == []


@pytest.mark.parametrize("cls,raw", MODEL_INPUTS)
def test_missing_extra_frozen_construct_and_copy(cls, raw):
    for key in raw:
        with pytest.raises(ValidationError):
            cls.model_validate({k: v for k, v in raw.items() if k != key})
    with pytest.raises(ValidationError):
        cls(**raw, unexpected=True)
    checked = cls(**raw)
    with pytest.raises(ValidationError):
        setattr(checked, next(iter(raw)), None)
    with pytest.raises(ValidationError):
        cls.model_construct(**raw, unexpected=True)
    with pytest.raises(ValidationError):
        checked.model_copy(update={"unexpected": 1})


@pytest.mark.parametrize("bad", ("", " x", "x ", "x\n", S.VALUE, StringChild("x"), 1, True))
@pytest.mark.parametrize("field", ("mapping_id", "engine_version", "schema_version", "quality_policy_version"))
def test_exact_top_level_text(field, bad):
    with pytest.raises(ValidationError):
        methodology_id(construction() | {field: bad})


@pytest.mark.parametrize("bad", ("", " x", "x ", "x\n", S.VALUE, StringChild("x"), 1, True))
@pytest.mark.parametrize("cls,field,raw", (
    (ConfigEntry, "name", {"name": "x", "value": 1}),
    (ConfigField, "name", {"name": "x", "value": 1}),
    (NamedDigest, "name", {"name": "x", "algorithm": "sha", "digest": "a" * 64}),
    (NamedDigest, "algorithm", {"name": "x", "algorithm": "sha", "digest": "a" * 64}),
    (NamedDigest, "digest", {"name": "x", "algorithm": "sha", "digest": "a" * 64}),
))
def test_exact_nested_text(cls, field, raw, bad):
    with pytest.raises(ValidationError):
        cls(**(raw | {field: bad}))


@pytest.mark.parametrize("bad", ("CODE\n", "lower", "BAD-CODE", "", S.VALUE, StringChild("CODE")))
def test_exact_codes(bad):
    with pytest.raises(ValidationError):
        methodology_id(construction() | {"hidden_input_codes": (bad,)})


BAD_SCALARS = (True, 1.5, S.VALUE, I.VALUE, F.VALUE, StringChild("x"), IntChild(1), DecimalChild("1"),
               Decimal("NaN"), Decimal("sNaN"), Decimal("Infinity"), b"x", 1j, date(2026, 1, 1), time(1),
               datetime(2026, 1, 1), DatetimeChild(2026, 1, 1, tzinfo=timezone.utc), DurationChild(seconds=1),
               {}, [], set(), frozenset(), Unordered(()), TupleChild((1,)), ConfigField(name="x", value=1))


@pytest.mark.parametrize("bad", BAD_SCALARS)
@pytest.mark.parametrize("position", ("direct", "sequence", "field"))
def test_scalar_rejections_before_hash(monkeypatch, bad, position):
    calls = []
    monkeypatch.setattr(module, "id_digest", lambda *args: calls.append(args))
    raw = with_value(bad if position == "direct" else (bad,))
    if position == "field":
        raw = with_value(({"fields": ({"name": "x", "value": bad},)},))
    with pytest.raises((ValidationError, ValueError)):
        methodology_id(raw)
    assert calls == []


def record():
    return ConfigRecord(fields=(ConfigField(name="quantity", value=Decimal("1.5")), ConfigField(name="side", value="BUY")))


def test_records_mixed_construction_immutability_and_identity():
    raw_record = {"fields": ({"name": "quantity", "value": Decimal("1.5")}, {"name": "side", "value": "BUY"})}
    raw = with_value((record(), deepcopy(raw_record)))
    before = deepcopy(raw)
    checked = Methodology(**raw)
    expected = methodology_id(with_value((record(), record())))
    assert methodology_id(checked) == methodology_id(raw) == expected
    assert raw == before
    assert all(type(r) is ConfigRecord for r in checked.config[0].value)
    assert all(type(f) is ConfigField for r in checked.config[0].value for f in r.fields)
    raw["config"][0]["value"][1]["fields"][0]["value"] = Decimal(9)
    assert methodology_id(checked) == expected
    with pytest.raises(ValidationError):
        checked.config[0].value[0].fields[0].value = Decimal(9)


@pytest.mark.parametrize("bad", (record(), {"fields": ({"name": "x", "value": 1},)},
                                  (record(), 1), (1, record()), (None,), ((1,),),
                                  ({"fields": ()},), ({"fields": ({"name": "x", "value": None},)},),
                                  ({"fields": ({"name": "x", "value": 1, "extra": True},)},),
                                  ({"fields": ({"name": "x", "value": 1},), "extra": True},)))
def test_invalid_record_shapes_zero_hash(monkeypatch, bad):
    calls = []
    monkeypatch.setattr(module, "id_digest", lambda *args: calls.append(args))
    with pytest.raises(ValidationError):
        methodology_id(with_value(bad))
    assert calls == []


@pytest.mark.parametrize("bad", ("Upper", "bad-name", "x\n", "1x"))
def test_name_patterns(bad):
    with pytest.raises(ValidationError):
        ConfigEntry(name=bad, value=1)


@pytest.mark.parametrize("field,value", (("mapping_id", "bad/name"), ("hidden_input_codes", ("Z", "A")),
                                         ("hidden_input_codes", ("A", "A")),
                                         ("hidden_input_codes", ["A"]),
                                         ("hidden_input_codes", TupleChild(("A",)))))
def test_patterns_and_code_order(field, value):
    with pytest.raises(ValidationError):
        methodology_id(construction() | {field: value})


@pytest.mark.parametrize("field", ("config", "rule_digests"))
def test_named_order_duplicates_and_exact_tuples(field):
    entries = (({"name": "a", "value": 1}, {"name": "z", "value": 2}) if field == "config" else
               ({"name": "a", "algorithm": "sha", "digest": "a" * 64}, {"name": "z", "algorithm": "sha", "digest": "b" * 64}))
    for bad in (entries[::-1], (entries[0], entries[0]), list(entries), TupleChild(entries)):
        with pytest.raises(ValidationError):
            methodology_id(construction() | {field: bad})


def test_record_field_order_and_quality_invariant():
    for fields in ((ConfigField(name="z", value=1), ConfigField(name="a", value=1)),
                   (ConfigField(name="a", value=1), ConfigField(name="a", value=2)),
                   [ConfigField(name="a", value=1)], TupleChild((ConfigField(name="a", value=1),))):
        with pytest.raises(ValidationError):
            ConfigRecord(fields=fields)
    with pytest.raises(ValidationError):
        methodology_id(construction() | {"hidden_input_codes": (QV,)})


def test_valid_nulls_and_empty_values_are_explicit():
    raw = construction() | {"mapping_id": None, "schema_version": None, "quality_policy_version": None,
                            "config": (), "rule_digests": (), "hidden_input_codes": ()}
    assert methodology_id(raw).startswith("mt1:")
    for cls, data in MODEL_INPUTS:
        for field in data:
            if cls is Methodology and field in ("mapping_id", "schema_version", "quality_policy_version"):
                continue
            if cls is ConfigEntry and field == "value":
                continue
            with pytest.raises(ValidationError):
                cls.model_validate(data | {field: None})
    assert ConfigEntry(name="x", value=()).value == ()


def nested_target(which):
    if which == "root":
        return Methodology(**construction()), lambda x: x, "engine_version", False
    if which == "entry":
        return ConfigEntry(name="x", value=1), lambda x: construction() | {"config": (x,)}, "name", "bad name"
    if which == "digest":
        return NamedDigest(name="x", algorithm="sha", digest="a" * 64), lambda x: construction() | {"rule_digests": (x,)}, "digest", "bad"
    if which == "record":
        return record(), lambda x: with_value((x,)), "fields", ()
    return ConfigField(name="x", value=1), lambda x: with_value(({"fields": (x,)},)), "value", True


@pytest.mark.parametrize("which", ("root", "entry", "digest", "record", "field"))
@pytest.mark.parametrize("attack", ("setattr", "dict", "construct", "copy", "subclass"))
def test_forged_nested_instances_zero_hash(monkeypatch, which, attack):
    obj, surround, field, bad = nested_target(which)
    calls = []
    monkeypatch.setattr(module, "id_digest", lambda *args: calls.append(args))
    if attack == "setattr":
        object.__setattr__(obj, field, bad)
    elif attack == "dict":
        obj.__dict__[field] = bad
    elif attack in ("construct", "copy"):
        # Bypass our validated shortcuts deliberately, as a malicious caller can.
        values = dict(obj.__dict__) | {field: bad}
        obj = (BaseModel.model_construct.__func__(type(obj), **values) if attack == "construct" else
               BaseModel.model_copy(obj, update={field: bad}))
    else:
        child = type("Child", (type(obj),), {})
        obj = child(**dict(obj.__dict__))
    with pytest.raises(ValidationError):
        methodology_id(surround(obj))
    assert calls == []


@pytest.mark.parametrize("factory", (DictChild, OrderedDict, UserDict, MappingProxyType))
@pytest.mark.parametrize("which", ("entry", "digest", "record", "field"))
def test_nested_mapping_kinds_zero_hash(monkeypatch, factory, which):
    obj, surround, _, _ = nested_target(which)
    bad = factory(dict(obj.__dict__))
    calls = []
    monkeypatch.setattr(module, "id_digest", lambda *args: calls.append(args))
    with pytest.raises(ValidationError):
        methodology_id(surround(bad))
    assert calls == []


class HostileTimezone(tzinfo):
    def __init__(self):
        self.calls = []
    def utcoffset(self, dt):
        self.calls.append("utcoffset")
        raise AssertionError("timezone callback")
    def dst(self, dt):
        self.calls.append("dst")
        raise AssertionError("timezone callback")
    def tzname(self, dt):
        self.calls.append("tzname")
        raise AssertionError("timezone callback")


@pytest.mark.parametrize("nested", (False, True))
def test_timezone_rejection_has_zero_callbacks_and_hash(monkeypatch, nested):
    zone = HostileTimezone()
    value = datetime(2026, 1, 1, tzinfo=zone)
    if nested:
        value = ({"fields": ({"name": "x", "value": value},)},)
    calls = []
    monkeypatch.setattr(module, "id_digest", lambda *args: calls.append(args))
    with pytest.raises(ValueError):
        methodology_id(with_value(value))
    assert zone.calls == calls == []


@pytest.mark.parametrize("zone", (timezone.utc, timezone(timedelta(hours=2)), ZoneInfo("Europe/Stockholm"), TzInfo(7200)))
def test_supported_timezones_normalize(zone):
    utc = datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert methodology_id(with_value(utc)) == methodology_id(with_value(utc.astimezone(zone)))
    assert Methodology(**with_value(utc.astimezone(zone))).config[0].value.tzinfo is timezone.utc


def test_fold_distinct_instants():
    local = datetime(2026, 11, 1, 1, 30, tzinfo=ZoneInfo("America/New_York"))
    assert methodology_id(with_value(local)) != methodology_id(with_value(local.replace(fold=1)))


def test_exact_admission_before_coercion_and_scalar_meanings():
    adapter = TypeAdapter(tuple[int, ...], config=ConfigDict(strict=True))
    assert adapter.validate_python(TupleChild((1,))) == (1,)
    with pytest.raises(ValidationError):
        methodology_id(with_value(TupleChild((1,))))
    for value in (1, "x", Decimal("1.2"), timedelta(seconds=1), datetime(2026, 1, 1, tzinfo=timezone.utc)):
        assert type(ConfigField(name="x", value=value).value) is type(value)
    assert methodology_id(with_value(3600)) != methodology_id(with_value(timedelta(seconds=3600)))
    assert methodology_id(with_value("2026-01-01T00:00:00Z")) != methodology_id(with_value(datetime(2026, 1, 1, tzinfo=timezone.utc)))
    for value in (None, True, 1):
        with pytest.raises(ValidationError):
            methodology_id(value)


def test_decimal_context_zero_and_spelling():
    expected = methodology_id(with_value(Decimal("123456789.123456789")))
    with localcontext() as ctx:
        ctx.prec = 2
        assert methodology_id(with_value(Decimal("123456789.123456789"))) == expected
    assert methodology_id(with_value(Decimal("-0"))) == methodology_id(with_value(Decimal("0.00")))
    assert methodology_id(with_value(Decimal("1.50"))) == methodology_id(with_value(Decimal("1.5")))
    assert methodology_id(with_value(Decimal("1.51"))) != methodology_id(with_value(Decimal("1.5")))


def reverse_dictionary_keys(value):
    """Change mapping insertion order only; retain every sequence position and duplicate."""
    if type(value) is dict:
        return {key: reverse_dictionary_keys(item) for key, item in reversed(tuple(value.items()))}
    if type(value) is tuple:
        return tuple(reverse_dictionary_keys(item) for item in value)
    return value


@pytest.mark.parametrize("level", ("methodology", "record", "field", "digest"))
def test_dictionary_insertion_order_at_each_construction_level(level):
    name = "M8" if level == "digest" else "M6"
    original = construction(name)
    changed = deepcopy(original)
    if level == "methodology":
        changed = dict(reversed(tuple(changed.items())))
        assert tuple(changed) != tuple(original)
    elif level == "digest":
        changed["rule_digests"] = (dict(reversed(tuple(changed["rule_digests"][0].items()))),)
        assert tuple(changed["rule_digests"][0]) != tuple(original["rule_digests"][0])
    else:
        entry = next(entry for entry in changed["config"] if entry["name"] == "orders")
        if level == "record":
            # ConfigRecord has one key, so there is no distinct key permutation.
            # Reconstruct each record through reversed items and retain its tuple position.
            entry["value"] = tuple(dict(reversed(tuple(record.items()))) for record in entry["value"])
            assert all(tuple(record) == ("fields",) for record in entry["value"])
        else:
            for record in entry["value"]:
                record["fields"] = tuple(dict(reversed(tuple(field.items()))) for field in record["fields"])
                assert all(tuple(field) == ("value", "name") for field in record["fields"])
    assert methodology_id(changed) == methodology_id(original) == PINNED_IDS[name]
    assert original == construction(name)


def test_cross_process_hash_seeds_repeatability_and_input_immutability():
    raw = construction("M6")
    before = deepcopy(raw)
    for _ in range(3):
        assert methodology_id(raw) == PINNED_IDS["M6"]
    assert raw == before
    outputs = []
    code = '''import json
from tests.test_fusion_methodology_identity import construction, reverse_dictionary_keys
from traid.fusion import methodology_id
results = [methodology_id(reverse_dictionary_keys(construction(name))) for name in ("M6", "M8")]
print(json.dumps(results))
'''
    for seed in ("0", "12345"):
        env = dict(os.environ, PYTHONHASHSEED=seed, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(ROOT / "src"))
        output = subprocess.check_output([sys.executable, "-B", "-c", code], cwd=ROOT, env=env, text=True)
        outputs.append(json.loads(output))
    assert outputs == [[PINNED_IDS["M6"], PINNED_IDS["M8"]]] * 2


def test_public_exports_and_remaining_prohibitions():
    for name in ("Methodology", "ConfigEntry", "ConfigRecord", "ConfigField", "NamedDigest", "methodology_id"):
        assert getattr(fusion, name) is getattr(module, name)
        assert name in fusion.__all__
    assert not {"assessment_id", "ac_id", "EvidenceUnit", "fuse", "LineageEdge", "Relation"} & set(vars(fusion))
    assert fusion.ROLE_RULES_ACTIVE == ()
    assert len(fusion.EvidenceRole) == 5


def test_import_and_authority_boundary():
    tree = ast.parse(Path(module.__file__).read_text())
    allowed = {"__future__", "datetime", "decimal", "typing", "pydantic", "traid.fusion.models", "traid.fusion.serialization"}
    assert not any(isinstance(n, ast.Import) for n in ast.walk(tree))
    assert {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} <= allowed
    forbidden = ("support", "contradict", "score", "alignment", "strength", "confidence", "probability", "weight", "readiness", "priority", "forecast")
    for cls in MODELS:
        assert not any(word in name.lower() for name in cls.model_fields for word in forbidden)
    names = {n.name for n in ast.walk(tree) if isinstance(n, (ast.ClassDef, ast.FunctionDef))}
    names.update(name for name in vars(module) if not name.startswith("__"))
    assert {"MText", "Name", "Code", "ConfigScalar", "ConfigValue"} <= names
    assert not any(word in name.lower() for name in names for word in forbidden)
    assert not {"methodology_state", "MethodologyState", "registry", "METHODOLOGY_NOT_ESTABLISHED", "fuse"} & set(vars(module))
