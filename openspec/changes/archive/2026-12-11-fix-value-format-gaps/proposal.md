# Proposal

## Why

The PlatynUI session ran BareMetal behind our server. `Wait Until Exists    //Button[@Name="OK"]    query_overrides={'timeout': 1}` failed on the client before anything was sent, with "TypeError: TypedDict does not support instance and class checks". `query_overrides` is declared as `QuerySettingsDict | None`, a `TypedDict`. A probe of about 70 declared types, encoded on one side and decoded on the other with the types as the library definition names them, found more gaps in the value format:

- **TypedDict and protocols:** a `TypedDict` or a `Protocol` at a place where a dict or a list arrives makes encoding fail with a `TypeError`, on the client and on the server. A protocol that names `__json_form__` and `__from_json_form__` makes decoding give `None`.
- **Abstract containers:** with `Sequence[Point]`, `Iterable[Point]`, `Mapping[str, Color]` and the other abstract containers of a list or a dict, the sender writes the items in their declared form, but the receiver does not build them: it gets dicts and texts instead of points and members.
- **Flags:** a value of an `enum.Flag` that is no single member, such as `Perm.R | Perm.X`, an `IntFlag` with bits that no member names, and the empty flag fail to decode, also with pickles where the type is declared. The empty flag of a declared type silently becomes `None`.
- **Pure paths:** `PurePath`, `PurePosixPath` and `PureWindowsPath` cannot travel without pickles, although Robot Framework makes a `PurePath` from text on the client.
- **Time zones:** a `datetime` with a `ZoneInfo` arrives with a fixed offset; the time zone is lost.

## What Changes

- **TypedDict:** a dict for a declared `TypedDict` travels as a JSON object, and the value of each key in the form of the key's declared type; decoding builds the value of each key by its type and gives a dict. A key that the `TypedDict` does not name travels as without a declared type.
- **Protocols:** a declared protocol counts as no declared type, in encoding and in decoding.
- **Abstract containers:** decoding by an abstract container that a list or a dict belongs to builds a list or a dict, with the items by their declared type, as encoding already writes them.
- **Flags:** a value of a flag travels as the name of its member, or as the names of its members joined by `|`, with unknown bits as a decimal number and the empty flag as `""`, such as `"R|X"` and `"X|8"`; decoding builds it back from that text.
- **Pure paths:** `PurePath`, `PurePosixPath` and `PureWindowsPath` travel in the form of `Path`, a text with `/`, and stay pure paths: the receiver builds the class that the type names, and for `PurePath` the pure path of its own system.
- **Time zones:** a `datetime` with a `ZoneInfo` travels with the name of its time zone after the offset, as RFC 9557 writes it, such as `"2025-01-01T12:00:00+01:00[Europe/Berlin]"`. The receiver builds it in that time zone; if it does not know the zone, it keeps the offset.
- **Docs:** the protocol reference, the guide "Values and types" and the roadmap.
- **Tests:** unit tests of each gap; Robot tests of keywords that take and return these values, with pickles and without, and of BareMetal's case of a `TypedDict | None` argument that the suite gives as text.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `protocol`: the forms of a `TypedDict`, of abstract containers, of flags, of pure paths and of a `datetime` with a time zone; a declared protocol counts as no declared type.
- `client`: keyword arguments and return values declared as a `TypedDict` or as an abstract container travel by the types that the declaration gives.

## Impact

- **Code:** `packages/protocol/src/robot_jsonrpcremote_protocol/values.py`. Client and server use it unchanged.
- **Wire format:** new forms for a flag that is no single member, for pure paths, and for a `datetime` with a `ZoneInfo`; the value of a declared key of a `TypedDict` and the items of an abstract container travel in their declared form. A single member of a flag and a `datetime` without a `ZoneInfo` keep their forms. Before, these values failed or changed their types.
- **Dependencies:** none new for the packages; `typing_extensions` is already a dependency of the protocol package. The dev dependencies get `tzdata` on Windows, which the tests of time zones need there.
- **Docs:** `docs/src/content/docs/reference/protocol.mdx`, `docs/src/content/docs/guides/values-and-types.mdx` and `docs/src/content/docs/roadmap.mdx`.
- **Users:** keywords with such arguments and return values, such as the waiting and action keywords of BareMetal with `query_overrides`, work through JsonRpcRemote.
