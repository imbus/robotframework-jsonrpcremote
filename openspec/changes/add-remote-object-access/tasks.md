# Tasks

This change starts once `add-remote-object-references` is implemented; it uses its types, libraries and suites. Every new test is run against a copy of the package without the part of the change that it covers, and must fail there. The task names that copy.

The unit tests extend the types of `tests/value_types.py`:

- `Cart` gets an attribute `name`, a list `items`, the methods `add_item(item)` and `merge(other)`, a private method `_check()`, and `__len__` and `__iter__` over its items;
- `Label`, with an attribute `text`, compares equal to another `Label` and to a `str` with the same text, and hashes by its text;
- `Unhashable`, a class whose `__hash__` is `None`;
- `numbers(n)`, a generator function that records each item it produces in a list of the module.

The Robot tests extend `atests/libraries/references_types.py` and `atests/libraries/ReferencesLib.py` of `add-remote-object-references` in the same way: `Cart` as above, `Label`, and the keywords `Open Label`, `Numbers`, `Produced Items` and `Change Cart Name`.

## 1. The requests and the fields of a reference in the protocol package

- [ ] 1.1 In `packages/protocol/src/robot_jsonrpcremote_protocol/__init__.py`, add the requests `robot/get_attribute`, `robot/call_method` and `robot/operation` to the server's definition, with `GetAttributeParams`, `CallMethodParams` and `OperationParams`, each answered with a `RunKeywordResult` (design decision 1). In `tests/protocol/test_protocol.py`, add `test_object_requests_are_requests_of_the_server` and `test_object_request_params_read_and_write_as_json`. No Robot test: client and server use them from group 2 on, whose Robot tests are those of 3.4. Verify the failures in copies that declare them as notifications and that name the params differently.
- [ ] 1.2 In `packages/protocol/src/robot_jsonrpcremote_protocol/values.py`, add `hash`, `operations` and `methods` to the references that the server's references make, memoized per class (design decision 2), and read them on the client's side, with `null` or an empty list for a missing field. In `tests/protocol/test_protocol_values.py`, add:
  - `test_a_reference_names_the_operations_and_methods_of_its_class`, with `Cart`, which also checks that `_check` is not named and that `name` is no method;
  - `test_a_reference_carries_the_hash_of_its_object` and `test_a_reference_to_an_unhashable_object_carries_no_hash`, with `Label` and `Unhashable`;
  - `test_a_reference_to_a_generator_names_iter_and_next`;
  - `test_a_reference_without_the_new_fields_reads_as_empty`;
  - `test_the_methods_of_a_pyo3_class_exclude_its_getters`, with a class with a property, for the getters of extension types.

  No Robot test, for the reason of 1.1. Verify the failures in copies that list private names, that list properties as methods, and that look up the operations on the object instead of its class.
- [ ] 1.3 Update `docs/src/content/docs/reference/protocol.mdx`: the three requests with their params and results, the end of an iterator, the codes of their refusals, and the fields `hash`, `operations` and `methods` of a reference. Review the protocol package against the page.

## 2. The server answers object requests

- [ ] 2.1 In `packages/server/src/robot_jsonrpcremote_server/_endpoint.py` and `_runner.py`, answer the three requests in the runner thread, submitted to `_command_queue` before the handler's first `await`; encode the value of the result as a keyword's return value, counting its references once; report an exception as the `error` of the result; and refuse with `-32602` an unknown reference, a name that starts with `_` and an unknown operation, before touching the object (design decisions 1 and 7). In `tests/server/test_server_end_to_end.py`, with a raw client and `ReferencesLib`, add:
  - `test_get_attribute_reads_the_attribute` and `test_get_attribute_of_a_missing_name_is_an_attribute_error`;
  - `test_call_method_calls_the_method_with_its_arguments`, also with a reference among the arguments;
  - `test_operation_compares_and_gives_the_truth_value`, for `eq` of a `Label` with its text and `bool` of an empty `Cart`;
  - `test_operation_next_gives_one_item_and_ends_with_stop_iteration`, with `Numbers`, which has produced exactly one item after the first `next`;
  - `test_an_object_in_a_result_is_a_reference_that_can_be_released`;
  - `test_an_exception_of_a_method_is_the_error_of_the_result`, after which the session keeps working;
  - `test_object_requests_run_in_the_runner_thread`, with `ThreadBound`;
  - `test_a_private_name_is_refused`, `test_an_unknown_reference_is_refused` and `test_an_unknown_operation_is_refused`, with `-32602` and an object that records that it was not touched.

  No Robot test here: the client's side comes in group 3, whose Robot tests in 3.4 run against this server. Verify the failures in copies that run the requests on the event loop, that resolve the reference before checking the name, that count a reference per occurrence, and that answer an exception with a JSON-RPC error.
- [ ] 2.2 In `__main__.py`, add `--object-access`/`--no-object-access` with `ROBOT_JSONRPC_OBJECT_ACCESS`, as for pickles, and answer the three requests with `-32601` and a message that names `--no-object-access` when it is off (design decision 8). Add:
  - in `tests/server/test_server_cli.py`: `test_object_access_turned_off_from_the_environment`, `test_command_line_takes_precedence_for_object_access` and `test_object_access_value_that_is_no_truth_value_is_a_usage_error`, with exit code 2 and without a traceback;
  - in `tests/server/test_server_end_to_end.py`: `test_object_requests_are_refused_with_no_object_access`, where the object records that it was not touched, and `test_references_stay_usable_with_no_object_access`.

  Verify the failures in copies that ignore the option, that read the variable as any non-empty text, and that resolve the reference before refusing.
- [ ] 2.3 Update `docs/src/content/docs/reference/server.mdx`: `--object-access`, `--no-object-access` and `ROBOT_JSONRPC_OBJECT_ACCESS`, and what a client can reach with object access turned on. Review the server against the page.

## 3. The client's remote objects

- [ ] 3.1 In `src/JsonRpcRemote/__init__.py`, give `RemoteObject` attribute reads and methods (design decisions 2, 3 and 5):
  - `__getattr__` returns a bound `RemoteMethod` for a name in `methods`, without a request, and sends `robot/get_attribute` for any other name that does not start with `_`;
  - `RemoteMethod` sends `robot/call_method` with its arguments, encoded as keyword arguments;
  - requests flush pending releases first;
  - a request raises `RuntimeError` on the session's loop thread, and the `TypeError` of an ended session without a request;
  - exceptions are raised as design decision 6 gives them;
  - each `robot/call_method` is logged at `DEBUG` with the class and the method name, without the arguments.

  In `tests/client/test_client_values.py`, against the fake server, add:
  - `test_reading_an_attribute_asks_the_server_each_time`;
  - `test_an_attribute_that_holds_an_object_gives_a_remote_object`;
  - `test_getting_a_method_sends_no_request_and_calling_it_sends_one`;
  - `test_a_remote_object_as_the_argument_of_a_method_travels_as_its_reference`;
  - `test_hasattr_of_a_missing_name_is_false`;
  - `test_another_exception_names_its_type_and_message`;
  - `test_a_request_of_an_ended_session_raises_type_error_without_a_request`;
  - `test_a_request_on_the_loop_thread_raises_runtime_error`;
  - `test_pending_releases_go_ahead_of_an_object_request`;
  - `test_a_method_call_is_logged_without_its_arguments`.

  Remove `test_reading_an_attribute_of_a_remote_object_names_the_class_and_the_server` of `add-remote-object-references`, whose requirement this change removes, and keep the test that a name with `_` fails without a request. No Robot test here; 3.4 has them. Verify the failures in copies that read methods with `robot/get_attribute`, that map every exception to `RemoteError`, and that send a request for a name with `_`.
- [ ] 3.2 Give `RemoteObject` the forwarded operations (design decisions 2, 3 and 4): one cached subclass per set of `operations`; `==`, `!=`, `<`, `<=`, `>`, `>=` and `bool()` through `robot/operation`, with the same reference of the same session equal without a request and a remote object of another session not equal without a request; `len()`, `in`, `[]`, calling, `iter()` and `next()` as their operations allow; and `hash()` from the reference. In `tests/client/test_client_values.py`, add:
  - `test_equality_asks_the_server_except_for_the_same_reference`;
  - `test_a_remote_object_of_another_session_is_not_equal_without_a_request`;
  - `test_two_references_that_the_server_finds_equal_have_the_same_hash`, with `Label`;
  - `test_a_remote_object_without_a_hash_is_unhashable`;
  - `test_bool_asks_the_server`;
  - `test_a_remote_object_without_operations_is_not_iterable_or_sized`, where `len()` raises `TypeError` without a request;
  - `test_iterating_a_remote_iterable_gives_remote_objects_one_request_each`;
  - `test_iter_of_a_remote_iterator_is_the_iterator_itself`;
  - `test_the_end_of_a_remote_iterator_raises_stop_iteration`.

  Replace `test_different_references_are_not_equal` of `add-remote-object-references` by the first of these. No Robot test here; 3.4 has them. Verify the failures in copies with one class for all remote objects, that hash by the reference text, that fetch several items per request, and that ask the server for the same reference.
- [ ] 3.3 Update `docs/src/content/docs/reference/library.mdx`, under Keyword arguments and return values: attributes and methods of a `RemoteObject`, the operations it forwards, what stays local, how exceptions arrive, and that each read asks the server. Review the client against the page.
- [ ] 3.4 Extend `atests/values/references.robot` with these tests, against the shared server:
  - `Extended Variable Syntax Reads Attributes`, `${cart.name}`, and `An Attribute Read Gives The Current Value`, around `Change Cart Name`;
  - `A Method Returns A Value And Changes The Object`, `${cart.add_item('apple')}` and `Count Items`;
  - `A Method Takes A Remote Object`, `${cart.merge($other)}`;
  - `A Remote Object Compares With A Value As On The Server`, `Should Be Equal    ${label}    OK` with `Open Label`;
  - `IF Uses The Truth Value Of The Server`, with an empty cart;
  - `A FOR Loop Over A Remote Iterable`, over the items of a cart;
  - `A Remote Iterator Produces One Item Per Request`, with `Numbers` and `Produced Items`, taking two items with `Evaluate    next($it)`;
  - `hasattr Of A Missing Name Is False`, `Should Not Be True    hasattr($cart, 'missing')`;
  - `A Private Name Fails Without A Request`, for `${cart._check()}`;
  - `An Exception Of A Method Names Its Type`;
  - `A Remote Object Of An Ended Session Fails To Read`, with the import with `rpc_scope=TEST` of `add-remote-object-references`;
  - `Object Access Is Refused With --no-object-access`, against a server of its own started with that option through a new argument `object_access` of `Start Jsonrpc Server` in `atests/resources/ServerControl.py`, where passing the remote object back to a keyword still works.

  Verify that each test fails against the code of `add-remote-object-references` alone, and in the copy of the task that its behavior comes from: 2.1, 2.2, 3.1 or 3.2.
- [ ] 3.5 Extend the section "Objects that stay on the server" of `docs/src/content/docs/guides/values-and-types.mdx` with attributes, methods, comparisons and iteration, and the example `docs/examples/references/` with them, run by `tests/docs/test_docs_examples.py`. List object access as available in `docs/src/content/docs/roadmap.mdx`. Review the implementation against the pages.

## 4. Integration checks

- [ ] 4.1 Run `uv run ruff check .`, `uv run ruff format --check .` and `uv run mypy`, and verify that they pass.
- [ ] 4.2 Run `uv run --all-packages pytest` and `uv run --all-packages robotcode run`, and verify that all unit tests and all Robot suites pass.
- [ ] 4.3 Run `npm run build` in `docs/` and `uv run --all-packages pytest tests/docs/test_docs_examples.py`, and verify that the site builds without broken links and that the examples run.

## Workflow follow-up

- Run PlatynUI's BareMetal library with `use_mock=True` behind `robot-jsonrpcremote-server --stdio`, and check its documented uses: `${el.name}`, `${el.role}`, `${attr.value}`, `${attr.owner()}`, `IF ${el}` and `FOR ... IN @{el.children()}`.
- Archive the change after `add-remote-object-references` is archived, since it modifies that change's requirements.
