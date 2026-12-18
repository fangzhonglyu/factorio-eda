"""Closed, typed JSON codec for immutable snapshot records. No Python class names on disk."""

import json
from dataclasses import is_dataclass
from fractions import Fraction
from functools import cache
from types import UnionType
from typing import Literal, Union, get_args, get_origin, get_type_hints

from .checks import DesignError

_hints = cache(get_type_hints)


def _convert(cls, value, path, *, reading):
    """Read a JSON value into the declared type, or check and encode a Python value."""

    def convert(typ, item, suffix):
        return _convert(typ, item, f"{path}.{suffix}", reading=reading)

    kind, args = get_origin(cls), get_args(cls)
    if kind in (UnionType, Union) and type(None) in args:
        return None if value is None else _convert(args[0], value, path, reading=reading)
    if is_dataclass(cls):
        fields = _hints(cls)
        if reading:
            if not isinstance(value, dict):
                raise DesignError("schema", path, "expected an object")
            diff = fields.keys() ^ value.keys()
            if diff:
                raise DesignError("schema", path, f"missing or unexpected fields {sorted(diff)}")
            return cls(**{k: convert(t, value[k], k) for k, t in fields.items()})
        if type(value) is cls:
            return {k: convert(t, getattr(value, k), k) for k, t in fields.items()}
    elif kind is tuple and type(value) is (list if reading else tuple):
        if args[-1] is not Ellipsis and len(value) != len(args):
            raise DesignError("schema", path, f"expected {len(args)} elements")
        result = [
            convert(args[0] if args[-1] is Ellipsis else args[i], v, i) for i, v in enumerate(value)
        ]
        return tuple(result) if reading else result
    elif kind is Literal and type(value) is str and value in args:
        return value
    elif cls is Fraction:
        if reading and type(value) is str:
            try:
                return Fraction(value)
            except (ValueError, ZeroDivisionError) as exc:
                raise DesignError("schema", path, "invalid rational") from exc
        if not reading and type(value) in (int, Fraction):
            return str(value)
    elif cls in (int, str) and type(value) is cls:
        return value
    raise DesignError("schema", path, f"expected {cls}, received {value!r}")


def _unique(pairs):
    obj = {}
    for name, value in pairs:
        if name in obj:
            raise DesignError("schema", name, "duplicate JSON key")
        obj[name] = value
    return obj


def decode(cls, payload: str, *, upgrade=None):
    data = json.loads(payload, object_pairs_hook=_unique)
    return _convert(cls, upgrade(data) if upgrade else data, "design", reading=True)


def encode(snapshot):
    return _convert(type(snapshot), snapshot, "design", reading=False)
