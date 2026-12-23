"""Read YAML that somebody else wrote. Whatever is wrong with it becomes one typed error."""

from __future__ import annotations

import reprlib
from pathlib import Path
from typing import Any

import yaml

from aethens.limits import MAX_META_BYTES

_REPR = reprlib.Repr()
_REPR.maxlevel = 2
_REPR.maxstring = _REPR.maxother = 200


class UnreadableYamlError(ValueError):
    """The file is not usable YAML. Callers add which file, and raise their own error type."""


def show(value: object) -> str:
    """``repr`` for an error message, cut to a sensible length.

    Aliases let a file of a few hundred bytes describe a value that prints as gigabytes.
    """
    try:
        return _REPR.repr(value)
    except ValueError:  # an int with more digits than Python converts
        return f"<{type(value).__name__}>"


class _StrictLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate mapping keys instead of silently keeping the last one."""


def _construct_mapping(loader: _StrictLoader, node: yaml.MappingNode) -> dict[Any, Any]:
    seen: set[Any] = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node)
        line = key_node.start_mark.line + 1
        try:
            duplicate = key in seen
        except TypeError:  # unhashable
            raise UnreadableYamlError(f"the key at line {line} is not a plain value") from None
        if duplicate:
            raise UnreadableYamlError(f"duplicate key {show(key)} at line {line}")
        seen.add(key)
    return loader.construct_mapping(node)


def _construct_str(loader: _StrictLoader, node: yaml.ScalarNode) -> str:
    text = str(loader.construct_scalar(node))
    if text.isascii():
        return text
    try:
        # JSON is YAML, and json.dumps writes an emoji as a pair of surrogate escapes. PyYAML
        # leaves the two halves separate, and then nothing can encode the string.
        return text.encode("utf-16", "surrogatepass").decode("utf-16")
    except UnicodeDecodeError:
        line = node.start_mark.line + 1
        raise UnreadableYamlError(f"the string at line {line} is not valid Unicode") from None


_StrictLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_mapping,
)
_StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_SCALAR_TAG, _construct_str)


def read_yaml(path: Path) -> Any:
    """Parse one YAML file. Raises :class:`UnreadableYamlError` and nothing else."""
    try:
        with open(path, "rb") as fh:
            data = fh.read(MAX_META_BYTES + 1)
    except OSError as exc:
        raise UnreadableYamlError(f"cannot read the file: {exc.strerror or exc}") from None
    if len(data) > MAX_META_BYTES:
        raise UnreadableYamlError(f"the file is larger than {MAX_META_BYTES} bytes")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise UnreadableYamlError(f"not valid UTF-8: {exc}") from None
    try:
        return yaml.load(text, Loader=_StrictLoader)  # noqa: S506 - SafeLoader subclass
    except UnreadableYamlError:
        raise
    except RecursionError:
        raise UnreadableYamlError("invalid YAML: nested too deeply") from None
    except Exception as exc:
        # Not only YAMLError: PyYAML leaks ValueError (dates, long integers), KeyError
        # (``!!bool x``), IndexError (``!!int ''``) and AttributeError (``!!timestamp x``).
        kind = "" if isinstance(exc, yaml.YAMLError) else f"{type(exc).__name__}: "
        raise UnreadableYamlError(f"invalid YAML: {kind}{str(exc)[:500]}") from None
