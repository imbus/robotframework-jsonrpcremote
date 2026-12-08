# Tasks

This change starts once `add-remote-object-references` is implemented, since both change the same functions of `values.py` and a test here uses references. Every new test is run against a copy of the package without the part of the change that it covers, and must fail there. The task names that copy.

The unit tests extend `tests/value_types.py`:

- `Vector`, with `dx` and `dy`, whose form is `{"dx": …, "dy": …}`, which compares equal by both;
- `Labelled`, whose form is `{"at": <a Vector>, "label": <a text>}`;
- `Mode`, whose form is a text, such as `"control"`;
- `HalfForm`, with `__json_form__` only;
- `Holding`, whose form holds a `Cart` of `add-remote-object-references`.

## 1. The form protocol

- [ ] 1.1 In `packages/protocol/src/robot_jsonrpcremote_protocol/values.py`, let `_is_built_from_typed_json` accept a class with both methods. Encode its form through `_encode` without declared types, write `{"__type__", "value"}` for it where no type is declared and no pickles are agreed, and build it back through `__from_json_form__` after decoding the parts, with a `ValueDoesNotFitError` for an exception (design decisions 1 and 2). In `tests/protocol/test_protocol_values.py`, add:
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
- [ ] 1.2 Add `atests/libraries/forms_types.py`, on the module search path of client and server, with `Vector` as above, and `atests/libraries/FormsLib.py` with `Make Vector` (declared `-> Vector`), `Make Any Vector` (no return type), `Length Of` (takes a `Vector`) and `Make Bad Form`, whose form `Vector.__from_json_form__` refuses. Add the suite `atests/values/forms.robot` with:
  - `A Declared Return Value Arrives As Its Class`, which reads `${v.dx}` on the client;
  - `A Value Of The Class Goes Back As An Argument`;
  - `Without Pickles A Value Without A Declared Type Arrives As Its Class`, with its own import with `rpc_pickles=False`;
  - `A Server Without Pickles Sends The Form`, against a server of its own started with `--no-pickles`;
  - `A Form That The Class Refuses Fails The Call`, with a message worded as a failed conversion.

  Verify that the suite fails against the code without this change, and in the copies of 1.1.
- [ ] 1.3 Update the docs:
  - In `docs/src/content/docs/guides/values-and-types.mdx`, add the section "Classes with a form of their own": the two methods, what travels, that the class is needed on both sides, and that `__from_json_form__` checks what it gets. Extend `docs/examples/values-and-types/` with such a class, run by `tests/docs/test_docs_examples.py`.
  - In `docs/src/content/docs/reference/protocol.mdx`, list the protocol among the forms.
  - In `docs/src/content/docs/roadmap.mdx`, list it as available.

  Review the implementation against the pages.

## 2. Integration checks

- [ ] 2.1 Run `uv run ruff check .`, `uv run ruff format --check .` and `uv run mypy`, and verify that they pass.
- [ ] 2.2 Run `uv run --all-packages pytest` and `uv run --all-packages robotcode run`, and verify that all unit tests and all Robot suites pass.
- [ ] 2.3 Run `npm run build` in `docs/` and `uv run --all-packages pytest tests/docs/test_docs_examples.py`, and verify that the site builds without broken links and that the examples run.

## Workflow follow-up

- With PlatynUI's `remote-ready-python-objects`, check BareMetal behind a server with `--no-pickles`: `Get Pointer Position` and `${attr.value}` of `@Bounds` arrive as values on a client with PlatynUI installed.
- Archive the change after review.
