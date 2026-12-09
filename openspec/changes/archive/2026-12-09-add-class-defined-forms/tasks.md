# Tasks

This change starts once `add-remote-object-references` is implemented, since both change the same functions of `values.py` and a test here uses references. Every new test is run against a copy of the package without the part of the change that it covers, and must fail there. The task names that copy.

The unit tests extend `tests/value_types.py`:

- `Vector`, with `dx` and `dy`, whose form is `{"dx": …, "dy": …}`, which compares equal by both;
- `Labelled`, whose form is `{"at": <a Vector>, "label": <a text>}`;
- `Mode`, whose form is a text, such as `"control"`;
- `HalfForm`, with `__json_form__` only;
- `Holding`, whose form holds a `Cart` of `add-remote-object-references`.

## 1. The form protocol

- [x] 1.1 In `packages/protocol/src/robot_jsonrpcremote_protocol/values.py`, let `_is_built_from_typed_json` accept a class with both methods. Encode its form through `_encode` without declared types, write `{"__type__", "value"}` for it where no type is declared and no pickles are agreed, and build it back through `__from_json_form__` after decoding the parts, with a `ValueDoesNotFitError` for an exception (design decisions 1 and 2). In `tests/protocol/test_protocol_values.py`, add:
  - `test_a_class_with_its_own_form_travels_in_it_for_its_declared_type`;
  - `test_a_class_with_its_own_form_names_its_type_without_pickles`;
  - `test_a_class_with_its_own_form_is_pickled_without_a_declared_type`;
  - `test_a_form_can_be_a_scalar`, with `Mode`;
  - `test_a_typed_value_can_be_a_part_of_a_form`, with `Labelled`;
  - `test_a_reference_can_be_a_part_of_a_form`, with `Holding` and the server's references, decoded on the client to a remote object;
  - `test_a_class_with_only_one_method_has_no_form`, with `HalfForm`;
  - `test_a_form_that_the_class_refuses_does_not_fit`, whose `ValueError` names the type and the missing part;
  - `test_decoding_builds_a_class_with_its_own_form_by_its_name`.

  Verify the failures in copies that ignore the protocol, that flatten the form next to `__type__`, that pass the raw parts to `__from_json_form__`, and that accept a class with one method.
- [x] 1.2 Add `atests/libraries/forms_types.py`, on the module search path of client and server, with `Vector` as above, and `atests/libraries/FormsLib.py` with `Make Vector` (declared `-> Vector`), `Make Any Vector` (no return type), `Length Of` (takes a `Vector`) and `Make Bad Form`, whose form `Vector.__from_json_form__` refuses. Add the suite `atests/values/forms.robot` with:
  - `A Declared Return Value Arrives As Its Class`, which reads `${v.dx}` on the client;
  - `A Value Of The Class Goes Back As An Argument`;
  - `Without Pickles A Value Without A Declared Type Arrives As Its Class`, with its own import with `rpc_pickles=False`;
  - `A Server Without Pickles Sends The Form`, against a server of its own started with `--no-pickles`;
  - `A Form That The Class Refuses Fails The Call`, with a message worded as a failed conversion.

  The suite imports `FormsLib` with `rpc_pickles=False`, so that only the form can carry a vector: with pickles, a vector would also travel as a pickle, and with `add-remote-object-references`, a vector without a form would come back as a reference. For the same reason, `A Value Of The Class Goes Back As An Argument` makes its vector on the client, and `Vector.__from_json_form__` refuses a form whose `dx` or `dy` is no integer, which `Make Bad Form` returns.

  Verify that the suite fails against the code without this change, and in the copies of 1.1.
- [x] 1.3 Update the docs:
  - In `docs/src/content/docs/guides/values-and-types.mdx`, add the section "Classes with a form of their own": the two methods, what travels, that the class is needed on both sides, and that `__from_json_form__` checks what it gets. Extend `docs/examples/values-and-types/` with such a class, run by `tests/docs/test_docs_examples.py`.
  - In `docs/src/content/docs/reference/protocol.mdx`, list the protocol among the forms.
  - In `docs/src/content/docs/roadmap.mdx`, list it as available.

  Review the implementation against the pages.

## 2. Integration checks

- [x] 2.1 Run `uv run ruff check .`, `uv run ruff format --check .` and `uv run mypy`, and verify that they pass.
- [x] 2.2 Run `uv run --all-packages pytest` and `uv run --all-packages robotcode run`, and verify that all unit tests and all Robot suites pass.
- [x] 2.3 Run `npm run build` in `docs/` and `uv run --all-packages pytest tests/docs/test_docs_examples.py`, and verify that the site builds without broken links and that the examples run.

## 3. Review follow-up

- [x] 3.1 Write a form that is `null`, a typed value or a reference as `{"__type__", "value"}` also at a declared place (design decision 3). Add `Span` (a tuple form), `Nothing` (a null form) and `Wrapping` (a form that is the wrapped object) to `tests/value_types.py`, and `test_a_form_that_the_receiver_would_misread_names_its_class_also_for_its_declared_type` and `test_a_form_that_is_a_reference_names_its_class_also_for_its_declared_type`. Verify the failures in a copy that writes the bare form.
- [x] 3.2 With pickles, write an object of a class with a form that pickle cannot copy in its form, and reduce it through `__from_json_form__` inside a pickle (design decision 3). Add `ExtVector`, whose `__reduce_ex__` raises, and `test_a_class_with_its_own_form_that_pickle_cannot_copy_travels_in_its_form_with_pickles`, for the server's and the client's references. Verify the failures in copies without either part.
- [x] 3.3 Name the class when `__json_form__` raises (design decision 3). Add `BrokenForm` and `test_a_form_that_cannot_be_made_names_the_class`, and `BrokenVector`, `Make Broken Vector` and the Robot test `A Form That Cannot Be Made Fails The Call With The Message Of The Server`, which also covers an error of the server during a keyword call. Verify the failures in a copy without the naming.
- [x] 3.4 Say in the guide and on the protocol page that a form is no object with a marker key, which forms the receiver writes tagged, that objects that pickle cannot copy travel in their form, and that `__from_json_form__` gets the parts decoded.

## 4. Typed API and checked decode

- [x] 4.1 In `values.py`, replace `Any` by the types of design decision 5: `JsonValue`, `ReferenceForm`, `References[C]`, `HasJsonForm[F]`, and `encode` and the overloads of `decode` with `TypeForm`. Export the three types from the package, and declare `typing_extensions` in `packages/protocol/pyproject.toml`. Type `SessionReferences` as `References[_Entry]` and the client's `_RemoteObjects` as `References[RemoteObject]`, and hide `RemoteObject.__getattr__` from type checkers. Let `tests/test_packaging.py` count `_typeshed`, which `values.py` imports for type checkers only, to the standard library. Adapt the tests and their doubles to the types. Verify that `uv run mypy` passes and that pyright reports nothing in the changed files.
- [x] 4.2 Check the decoded value against the declared type, with `check=False` for client and server, and let the example server decode the offsets of `Move` as `int` (design decision 5). In `tests/protocol/test_protocol_values.py`, add:
  - `test_a_value_of_its_declared_type_passes_the_check`;
  - `test_a_value_of_another_type_fails_the_check`, also unchecked;
  - `test_a_pickle_of_another_type_fails_the_check`;
  - `test_a_reference_to_an_object_of_another_type_fails_the_check`;
  - `test_a_type_that_cannot_be_checked_at_run_time_takes_the_value`, with a `TypedDict` and a protocol;
  - `test_decoding_gives_the_declared_type_to_a_type_checker`, whose `assert_type` mypy checks.

  Decode unchecked in the tests of the lenient rules: `test_null_is_none_for_a_declared_type`, `test_null_and_an_empty_list_need_nothing_of_an_unresolved_type` and the `Holder` of `test_a_reference_decodes_to_its_object_for_a_declared_type`. Verify the failures in copies without the check, without `float` for `int`, without `Literal`, `Annotated` and unions, without the items of dicts and lists, and without the guard for types that cannot be checked; and that mypy fails `assert_type` against a copy whose `decode` gives `object`. No Robot test: client and server decode unchecked, so a suite sees nothing of the check.
- [x] 4.3 On the protocol page, say that `decode` gives a value of the declared type and checks it, and let `Offset.__from_json_form__` of the guide's example take its form as `object`.
- [x] 4.4 Run the integration checks of section 2 again, and verify that they pass.

## Workflow follow-up

- With PlatynUI's `remote-ready-python-objects`, check BareMetal behind a server with `--no-pickles`: `Get Pointer Position` and `${attr.value}` of `@Bounds` arrive as values on a client with PlatynUI installed.
- Archive the change after review.
