"""C15 Slice 6: structural methodology identity only; no source or equivalence authority."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BeforeValidator, ConfigDict, Field, PlainValidator, model_validator, validate_call

from traid.fusion.models import FusionModel
from traid.fusion.serialization import id_digest, id_enc


def _text(value):
    if type(value) is not str or not value or value != value.strip():
        raise ValueError("exact nonempty unpadded text required")
    return value


MText = Annotated[str, BeforeValidator(_text)]
Name = Annotated[MText, Field(pattern=r"^[a-z][a-z0-9_]*$")]
Code = Annotated[MText, Field(pattern=r"^[A-Z][A-Z0-9_]*$")]


def _tuple(value):
    if type(value) is not tuple:
        raise ValueError("exact tuple required")
    return value


def _scalar(value):
    kind = type(value)
    if kind is str:
        return _text(value)
    if kind is int or kind is timedelta:
        return value
    if kind is Decimal and value.is_finite():
        return value
    if kind is datetime:
        id_enc(value)  # Reject unknown timezone types before invoking their callbacks.
        return value.astimezone(timezone.utc)
    raise ValueError("exact finite config scalar required")


ConfigScalar = Annotated[Any, PlainValidator(_scalar)]


class _MethodologyModel(FusionModel):
    model_config = ConfigDict(strict=True, revalidate_instances="always")

    @model_validator(mode="wrap")
    @classmethod
    def _admission(cls, value, handler):
        if type(value) is not dict and type(value) is not cls:
            raise ValueError("exact dictionary or declared model instance required")
        return handler(value)

    @classmethod
    def model_construct(cls, _fields_set=None, **values):
        return cls.model_validate(values)

    def model_copy(self, *, update=None, deep=False):
        return type(self).model_validate(super().model_copy(update=update, deep=deep))


def _ascending(values):
    if any(a >= b for a, b in zip(values, values[1:])):
        raise ValueError("names and codes must be unique and strictly ascending")


class ConfigField(_MethodologyModel):
    name: Name
    value: ConfigScalar


class ConfigRecord(_MethodologyModel):
    fields: Annotated[tuple[ConfigField, ...], BeforeValidator(_tuple), Field(min_length=1)]

    @model_validator(mode="after")
    def _order(self):
        _ascending(tuple(field.name for field in self.fields))
        return self


def _value(value):
    if value is None:
        return None
    if type(value) is tuple:
        if not value:
            return ()
        if all(type(item) in (dict, ConfigRecord) for item in value):
            return tuple(ConfigRecord.model_validate(item) for item in value)
        return tuple(_scalar(item) for item in value)
    return _scalar(value)


ConfigValue = Annotated[Any, PlainValidator(_value)]


class ConfigEntry(_MethodologyModel):
    name: Name
    value: ConfigValue


class NamedDigest(_MethodologyModel):
    name: Name
    algorithm: MText
    digest: Annotated[MText, Field(pattern=r"^[0-9a-f]{64}$")]


class Methodology(_MethodologyModel):
    mapping_id: Annotated[MText, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")] | None
    engine_version: MText
    schema_version: MText | None
    config: Annotated[tuple[ConfigEntry, ...], BeforeValidator(_tuple)]
    rule_digests: Annotated[tuple[NamedDigest, ...], BeforeValidator(_tuple)]
    quality_policy_version: MText | None
    hidden_input_codes: Annotated[tuple[Code, ...], BeforeValidator(_tuple)]

    @model_validator(mode="after")
    def _structure(self):
        _ascending(tuple(entry.name for entry in self.config))
        _ascending(tuple(entry.name for entry in self.rule_digests))
        _ascending(self.hidden_input_codes)
        if self.quality_policy_version is not None and "QUALITY_POLICY_VERSION_NOT_EXPOSED" in self.hidden_input_codes:
            raise ValueError("identified quality version cannot also be unavailable")
        return self


def _project_value(value):
    if type(value) is tuple:
        return tuple({field.name: field.value for field in item.fields}
                     if type(item) is ConfigRecord else item for item in value)
    return value


@validate_call(config=ConfigDict(strict=True))
def methodology_id(methodology: Methodology) -> str:
    """Hash the supplied structure; equality does not establish completeness or provenance."""
    projection = {
        "mapping_id": methodology.mapping_id,
        "engine_version": methodology.engine_version,
        "schema_version": methodology.schema_version,
        "config": {entry.name: _project_value(entry.value) for entry in methodology.config},
        "rule_digests": {entry.name: {"algorithm": entry.algorithm, "digest": entry.digest}
                         for entry in methodology.rule_digests},
        "quality_policy_version": methodology.quality_policy_version,
        "hidden_input_codes": methodology.hidden_input_codes,
    }
    return "mt1:" + id_digest("c15.mt.v1", projection)
