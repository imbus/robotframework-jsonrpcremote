# Tasks

Every new or changed test is run against a copy of the code without the part of the change that it covers, and must fail there. The task names that copy. The copies of section 2 serve the Robot tests of section 3 too.

## 1. Preparation

- [ ] 1.1 In `tests/value_types.py`, add the types of the unit tests: the `TypedDict` `Plan` with `when: datetime` and `point: Point`; a `TypedDict` of `typing_extensions` with `limit: NotRequired[ReadOnly[Decimal]]`; a `TypedDict` whose key refers to a name that does not exist; a protocol that is not `runtime_checkable`; a `runtime_checkable` protocol with a data member; a protocol that names `__json_form__` and `__from_json_form__`; the flag `Perm` with `R = 4`, `W = 2`, `X = 1` and `RW = 6`; and the `IntFlag` `IPerm` with `R = 4`, `W = 2` and `X = 1`.
- [ ] 1.2 In `pyproject.toml`, add `tzdata; sys_platform == 'win32'` to the dev dependencies and update `uv.lock` (design decision 7).

## 2. The protocol package

- [ ] 2.1 In `packages/protocol/src/robot_jsonrpcremote_protocol/values.py`, let `_fixed` give `NOT_DECLARED` for a protocol and a generic alias of one, told by `typing_extensions.is_protocol`, and let `_item_hint` ask a subclass check that gives false where `issubclass` raises (design decisions 1 and 2). In `tests/protocol/test_protocol_values.py`, add `test_a_protocol_declares_no_type`, for a dict and a list encoded for both protocols of 1.1 and for `[3, 4]` decoded for the protocol with the methods of a form, which covers the scenarios of "A protocol declares no type of a value". Verify that it fails in a copy without the change of `_fixed`, with the `TypeError` and with `None`.
- [ ] 2.2 Let `_hints` use `typing_extensions.get_type_hints`, tell a `TypedDict` with `typing_extensions.is_typeddict`, encode the value of each key in the dict branch of `_encode` by `_hints(cls).get(key, NOT_DECLARED)`, and decode it so in `_decode_declared`, giving `_NO_FORM` for JSON that is no object (design decision 3). Add, with and without pickles:
  - `test_a_declared_typeddict_travels_by_the_types_of_its_keys`, for `Plan`, `Plan | None` and `list[Plan]`, encoded and decoded back, which covers "A datetime and a dataclass in a TypedDict" and "Inside a union with None and inside a list". Verify that it fails in a copy that gives the values of a `TypedDict` no type, and its decoding half in a copy without the change of `_decode_declared`.
  - `test_a_key_with_markers_counts_by_its_type`, for the `TypedDict` of `typing_extensions`, which covers "A key with markers". Verify that it fails in a copy that uses `typing.is_typeddict`, and in a copy whose `_hints` uses `typing.get_type_hints`, the latter on Python 3.12.
  - `test_a_key_that_a_typeddict_does_not_name_travels_as_without_a_declared_type`, for a further key and for the `TypedDict` with the unresolved name, which covers "A further key" and "Types that cannot be resolved". Verify that it fails in a copy that looks up the type of a key with `[]` instead of `get`, and in a copy whose `_hints` does not catch the error of an unresolved name.
  - `test_a_list_for_a_declared_typeddict_travels_as_without_one`, which covers "A list for a declared TypedDict" of the modified requirement. Verify that it fails with the `TypeError` in a copy whose `_item_hint` asks `issubclass` directly.

  `test_a_type_that_cannot_be_checked_at_run_time_takes_the_value` stays as it is: the check still takes any value for a `TypedDict`.
- [ ] 2.3 In `_decode_declared`, build a list from a JSON array where `list` is a subclass of the declared class, and a dict from a JSON object where `dict` is, with the items by `_item_hint` (design decision 4). Add `test_an_abstract_container_declares_the_type_of_its_items`, with and without pickles, for `Sequence[Point]`, `Mapping[str, Color] | None` and a tuple for `Sequence[Point]`, which covers the scenarios of "An abstract container declares the type of its items". Verify that it fails in a copy without that branch.
- [ ] 2.4 Encode a flag that is no member as the names of its members joined by `|` with the unknown bits as a decimal number, and no bits as `""`; decode such a text, failing with a message that names a part that is no member (design decision 5). Add `test_a_flag_travels_as_the_names_of_its_members`, declared and with `__type__`, with and without pickles, which covers the scenarios of "A flag travels as the names of its members". Verify that it fails in a copy with the old encoding and decoding of enums, and its scenario of the empty flag in a copy that writes `.name`.
- [ ] 2.5 Make `PurePath`, `PurePosixPath` and `PureWindowsPath` kinds with a form, written with `as_posix()` and built with `cls(text)`, for a value whose class is exactly `PurePosixPath` or `PureWindowsPath` (design decision 6). Add `test_pure_paths_travel_as_a_text_with_slashes`, with and without pickles, which covers the scenarios of "Pure paths travel as a text with slashes", and a case for a `Path` at a place that declares `PurePath`, which stays a `Path`. Verify that it fails in a copy without the pure paths among the kinds, and its `Path` case in a copy that takes any `PurePath` instance.
- [ ] 2.6 Append `[key]` to the text of a `datetime` whose `tzinfo` is a `ZoneInfo` with a key, and read it back with `astimezone(ZoneInfo(key))`, keeping the offset where `ZoneInfo` raises (design decision 7). Add `test_a_datetime_with_a_zoneinfo_names_its_time_zone`, declared and with `__type__`, which covers "A time zone that the receiver knows", "The repeated hour" and "A time zone that the receiver does not know", and checks that a `datetime` in UTC keeps its form. Verify that it fails in a copy that writes no key, and its unknown zone in a copy that does not catch the error of `ZoneInfo`.

## 3. Client and server

- [ ] 3.1 In `atests/libraries/typed_values_types.py`, add the `TypedDict`s `Plan`, with `when: datetime` and `point: Point`, and `Overrides`, with `total=False`, `timeout: float` and `color: Color`; the flag `Perm`; the protocol `Shape`; and the protocol `Serializable`, which names the methods of a form. In `atests/libraries/TypedValuesLib.py`, add keywords that check the types of what they get, item by item and key by key, and return it: `same_plan(value: Plan) -> Plan`, `same_points(value: Sequence[Point]) -> Sequence[Point]`, `same_color_map(value: Mapping[str, Color]) -> Mapping[str, Color]`, `same_perm(value: Perm) -> Perm` and `same_pure_path(value: PurePath) -> PurePath`; and `describe_overrides(overrides: Overrides | None = None) -> str`, `time_zone_of(value: datetime) -> str`, `describe_shape(shape: Shape) -> str` and `make_serializable() -> Serializable`, which returns `[3, 4]`.
- [ ] 3.2 In `atests/resources/typed_values_vars.py` and `atests/values/value_format.robot`, add to `Declared Values Make A Round Trip`, which runs with pickles and without, a `Plan`, `[Point(1, 2)]`, `{"a": Color.RED}`, `Perm.R | Perm.X`, `Perm(0)` and `PurePath("folder") / "file.txt"`, for their keywords. That covers the client spec's scenarios "A return value", "A sequence of points" and "A mapping of members". Verify that the `Plan` fails with the `TypeError` against the code before this change, and each other new value in the copy of its part from section 2.
- [ ] 3.3 Add the tests:
  - `A TypedDict Argument Given As Text Travels By The Types Of Its Keys`, which calls `Describe Overrides` with `overrides={'timeout': 1, 'color': 'red'}`, as BareMetal's `query_overrides`, and covers "An argument that the suite gives as text";
  - `A Datetime Keeps Its Time Zone`, with pickles and without, which gives `Time Zone Of` and `Same Datetime` a `datetime` in `Europe/Berlin` and checks the zone on the server and of the result;
  - `A Protocol Declares No Type`, which gives `Describe Shape` a dict and checks that `Make Serializable` returns `[3, 4]`.

  Verify that the `TypedDict` test fails with the `TypeError` against the code before this change, and the others in the copy of their part from section 2. The `TypedDict` tests of 3.2 and 3.3 pass in the copies of 2.2, since a value without the types of its keys round-trips too: the forms of the keys are covered by the unit tests of 2.2.

## 4. Docs

- [ ] 4.1 In `docs/src/content/docs/reference/protocol.mdx`, section Values: give the form of a flag and of the pure paths in the table, the key of a `ZoneInfo` in the row of `datetime` with the fallback to the offset, and say that a declared `TypedDict` gives the type of the value of each key, that an abstract container of a list or a dict gives the type of its items, and that a protocol declares no type. In `docs/src/content/docs/guides/values-and-types.mdx`, section How values travel, name flags and pure paths among the typed values, and say that the types of the keys of a `TypedDict` and of the items of an abstract container count. In `docs/src/content/docs/roadmap.mdx`, name them among the typed values. The runnable example `docs/examples/values-and-types` stays as it is, as it shows a dataclass and an enum and the pages give the rest in words. Review `values.py` against the pages.

## 5. Integration checks

- [ ] 5.1 Run `uv run ruff check .`, `uv run ruff format --check .` and `uv run mypy`, and verify that they pass.
- [ ] 5.2 Run `uv run --all-packages pytest` and `uv run --all-packages robotcode run`, and verify that all unit tests and all Robot suites pass.
- [ ] 5.3 Run `npm run build` in `docs/` and `uv run --all-packages pytest tests/docs/test_docs_examples.py`, and verify that the site builds without broken links and that the examples run.
- [ ] 5.4 Ask Daniel to start the Windows VM, and run the unit tests of the protocol package and `atests/values/value_format.robot` there, where `PurePath` is a `PureWindowsPath` and `ZoneInfo` needs `tzdata`.

## Workflow follow-up

- Tell the PlatynUI session when the fix is on main, so that it checks `query_overrides` with BareMetal again.
- Archive the change after review.
