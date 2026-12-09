# Tasks

This change starts once `add-remote-object-references` is implemented; it uses its types, libraries and suites. Every new test is run against a copy of the package without the part of the change that it covers, and must fail there. The task names that copy.

The unit tests extend the types of `tests/value_types.py`:

- `Cart` gets an attribute `name`, a list `items`, the methods `add_item(item)` and `merge(other)`, a private method `_check()`, and `__len__` and `__iter__` over its items;
- `Label`, with an attribute `text`, compares equal to another `Label` and to a `str` with the same text, and hashes by its text;
- `Unhashable`, a class whose `__hash__` is `None`;
- `numbers(n)`, a generator function that records each item it produces in a list of the module.

The Robot tests extend `atests/libraries/references_types.py` and `atests/libraries/ReferencesLib.py` of `add-remote-object-references` in the same way: `Cart` as above, `Label`, and the keywords `Open Label`, `Numbers`, `Produced Items` and `Change Cart Name`.

## 1. The requests and the fields of a reference in the protocol package

- [x] 1.1 In `packages/protocol/src/robot_jsonrpcremote_protocol/__init__.py`, add the requests `robot/get_attribute`, `robot/call_method` and `robot/operation` to the server's definition, with `GetAttributeParams`, `CallMethodParams` and `OperationParams`, each answered with a `RunKeywordResult`, and the list `OPERATIONS` (design decision 1). Unlike the other requests, they are not abstract: by default, they answer `-32601`, so that a server that offers no object access, such as the example server, needs no change. In `tests/protocol/test_protocol.py`, add `test_object_requests_are_requests_of_the_server`, `test_object_request_params_read_and_write_as_json` and `test_a_server_that_leaves_out_object_requests_refuses_them`. No Robot test: client and server use them from group 2 on, whose Robot tests are those of 3.4. Verify the failures in copies that declare them as notifications, that name the params differently and that make them abstract.
- [x] 1.2 In `packages/protocol/src/robot_jsonrpcremote_protocol/values.py`, add `hash`, `operations` and `methods` to the references that the server's references make, memoized per class (design decision 2), and read them on the client's side, leaving out a field that is missing or not of its type. In `tests/protocol/test_protocol_values.py`, add:
  - `test_a_reference_names_the_operations_and_methods_of_its_class`, with `Cart`, which also checks that `_check` is not named and that `name` is no method;
  - `test_a_reference_carries_the_hash_of_its_object` and `test_a_reference_to_an_unhashable_object_carries_no_hash`, with `Label` and `Unhashable`;
  - `test_a_reference_to_a_generator_names_iter_and_next`;
  - `test_a_reference_without_the_new_fields_reads_as_empty`;
  - `test_the_methods_of_a_pyo3_class_exclude_its_getters`, with a class with a property, a `cached_property`, a class method and a static method, and with `io.BytesIO`, whose `closed` is a getter of an extension type;
  - `test_the_operations_come_from_the_class_without_its_metaclass`;
  - `test_the_operations_and_methods_are_found_once_per_class`.

  No Robot test, for the reason of 1.1. Verify the failures in copies that list private names, that list properties or a `cached_property` as methods, that look up the operations on the object or through `getattr` on the class, that find them for each reference, that let an unhashable object fail, and that take the new fields over unchecked or not at all.
- [x] 1.3 Update `docs/src/content/docs/reference/protocol.mdx`: the three requests with their params and results, the end of an iterator, the codes of their refusals, and the fields `hash`, `operations` and `methods` of a reference. Review the protocol package against the page.

## 2. The server answers object requests

- [x] 2.1 In `packages/server/src/robot_jsonrpcremote_server/_endpoint.py` and `_runner.py`, answer the three requests in the runner thread, submitted to `_command_queue` before the handler's first `await`; encode the value of the result as a keyword's return value, counting its references once; report an exception as the `error` of the result; and refuse with `-32602` an unknown reference, a name that starts with `_` and an unknown operation, before touching the object (design decisions 1 and 7). In `tests/server/test_server_end_to_end.py`, with a raw client and `ReferencesLib`, add:
  - `test_get_attribute_reads_the_attribute` and `test_get_attribute_of_a_missing_name_is_an_attribute_error`;
  - `test_call_method_calls_the_method_with_its_arguments`, also with a reference among the arguments;
  - `test_operation_compares_and_gives_the_truth_value`, for `eq` of a `Label` with its text and `bool` of an empty `Cart`;
  - `test_operation_next_gives_one_item_and_ends_with_stop_iteration`, with `Numbers`, which has produced exactly one item after the first `next`;
  - `test_an_object_in_a_result_is_a_reference_that_can_be_released`;
  - `test_an_exception_of_a_method_is_the_error_of_the_result`, after which the session keeps working;
  - `test_object_requests_run_in_the_runner_thread`, with `ThreadBound`;
  - `test_an_object_request_runs_after_the_call_before_it`, with `Change Cart Name` behind `Wait A Moment`;
  - `test_a_private_name_is_refused`, `test_an_unknown_reference_is_refused` and `test_an_unknown_operation_is_refused`, with `-32602` and a `Recorder` of `ReferencesLib`, which records each attribute read and operation except of `__class__`, which `isinstance()` reads;
  - `test_the_operations_of_the_server_are_those_of_the_protocol`.

  The argument decoding of keyword calls moves into `_decode_argument`, which object requests share, without Robot Framework's conversion. The result of an exception carries its traceback, as a failed keyword's does. No Robot test here: the client's side comes in group 3, whose Robot tests in 3.4 run against this server. Verify the failures in copies that run the requests on the event loop, that check no name, that count a reference per occurrence, that answer an exception with a JSON-RPC error, that apply any function of `operator`, and that take an unknown reference for `None`.
- [x] 2.2 In `__main__.py`, add `--object-access`/`--no-object-access` with `ROBOT_JSONRPC_OBJECT_ACCESS`, as for pickles, with one option class for both whose usage error names its own variable, and answer the three requests with `-32601` and a message that names `--no-object-access` when it is off (design decision 8). Add:
  - in `tests/server/test_server_cli.py`: `test_object_access_turned_off_from_the_environment`, `test_command_line_takes_precedence_for_object_access` and `test_object_access_value_that_is_no_truth_value_is_a_usage_error`, with exit code 2 and without a traceback;
  - in `tests/server/test_server_end_to_end.py`: `test_object_requests_are_refused_with_no_object_access`, where the object records that it was not touched, and `test_references_stay_usable_with_no_object_access`.

  Verify the failures in copies that ignore the option, that read the variable as any non-empty text, and that resolve the reference before refusing.
- [x] 2.3 Update `docs/src/content/docs/reference/server.mdx`: `--object-access`, `--no-object-access` and `ROBOT_JSONRPC_OBJECT_ACCESS`, and what a client can reach with object access turned on. Review the server against the page.

## 3. The client's remote objects

- [x] 3.1 In `src/JsonRpcRemote/__init__.py`, give `RemoteObject` attribute reads and methods (design decisions 2, 3 and 5):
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
  - `test_a_method_call_is_logged_without_its_arguments`;
  - `test_a_private_name_fails_without_a_request`, and `test_attribute_and_type_errors_keep_their_types`.

  The fake server of the tests answers the three requests. `__getattr__` is no longer hidden from type checkers: it gives the value of the server, whose type only the server knows, so its type is `Any`. `ValueFormat.decode` also takes `check` without a declared type. Remove `test_reading_an_attribute_of_a_remote_object_names_the_class_and_the_server` of `add-remote-object-references`, whose requirement this change removes. No Robot test here; 3.4 has them. Verify the failures in copies that read methods with `robot/get_attribute`, that map every exception to `RemoteError`, that send a request for a name with `_`, that send no pending releases first, that check no ended session, that check no loop thread, and that log the arguments.
- [x] 3.2 Give `RemoteObject` the forwarded operations (design decisions 2, 3 and 4): one cached subclass per set of `operations`; `==`, `!=`, `<`, `<=`, `>`, `>=` and `bool()` through `robot/operation`, with the same reference of the same session equal without a request and a remote object of another session not equal without a request; `len()`, `in`, `[]`, calling, `iter()` and `next()` as their operations allow; and `hash()` from the reference. In `tests/client/test_client_values.py`, add:
  - `test_equality_asks_the_server_except_for_the_same_reference`;
  - `test_a_remote_object_of_another_session_is_not_equal_without_a_request`;
  - `test_two_references_that_the_server_finds_equal_have_the_same_hash`, with `Label`;
  - `test_a_remote_object_without_a_hash_is_unhashable`;
  - `test_bool_asks_the_server`;
  - `test_a_remote_object_without_operations_is_not_iterable_or_sized`, where `len()` raises `TypeError` without a request;
  - `test_iterating_a_remote_iterable_gives_remote_objects_one_request_each`;
  - `test_iter_of_a_remote_iterator_is_the_iterator_itself`;
  - `test_the_end_of_a_remote_iterator_raises_stop_iteration`;
  - `test_len_in_getitem_and_calling_ask_the_server` and `test_taking_one_item_asks_for_one`.

  Replace `test_different_references_are_not_equal` of `add-remote-object-references` by the first of these, and drop the check of the hash from `test_the_same_reference_gives_the_same_remote_object`, whose reference carries none. No Robot test here; 3.4 has them. Verify the failures in copies with one class for all remote objects, that hash by the reference text, that fetch all items at `iter()`, and that ask the server for the same reference.
- [x] 3.3 Update `docs/src/content/docs/reference/library.mdx`, under Keyword arguments and return values: attributes and methods of a `RemoteObject`, the operations it forwards, what stays local, how exceptions arrive, and that each read asks the server. Review the client against the page.
- [x] 3.4 Extend `atests/values/references.robot` with these tests, against the shared server:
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
  - `Read The Name Of The Cart Of The Ended Session`, in the nested suite `ended_session.robot` of `add-remote-object-references`, with its import with `rpc_scope=TEST`;
  - `Object Access Is Refused With --no-object-access`, against a server of its own on port 8293 started with that option through a new argument `object_access` of `Start Jsonrpc Server` in `atests/resources/ServerControl.py`, where passing the remote object back to a keyword still works.

  Remove `Reading An Attribute Fails With A Clear Message` of `add-remote-object-references`, whose requirement this change removes. `A Method Takes A Remote Object` calls the method with `Evaluate    $cart.merge($other)`, and the truth value is checked with `IF    ${cart}` and `IF    not $cart`, since Robot Framework puts the text of `${cart}` into a longer condition. Verify that each test fails against the code of `add-remote-object-references` alone, and in the copy of the task that its behavior comes from: 2.2, 3.1 or 3.2.
- [x] 3.5 Extend the section "Objects that stay on the server" of `docs/src/content/docs/guides/values-and-types.mdx` with attributes, methods, comparisons and iteration, and the example `docs/examples/references/` with them, run by `tests/docs/test_docs_examples.py`. List object access as available in `docs/src/content/docs/roadmap.mdx`. Review the implementation against the pages.

## 4. Integration checks

- [x] 4.1 Run `uv run ruff check .`, `uv run ruff format --check .` and `uv run mypy`, and verify that they pass.
- [x] 4.2 Run `uv run --all-packages pytest` and `uv run --all-packages robotcode run`, and verify that all unit tests and all Robot suites pass.
- [x] 4.3 Run `npm run build` in `docs/` and `uv run --all-packages pytest tests/docs/test_docs_examples.py`, and verify that the site builds without broken links and that the examples run.

## 5. Review follow-up

- [x] 5.1 Raise `IndexError` and `KeyError` as such on the client, too, and let the server name the built-in type of `OBJECT_ERRORS` for an exception of a subclass, with the name of the subclass in front of the message (design decision 6). Add `Shelf` with `__getitem__` and `__len__` only, whose `__getattr__` raises `MissingItemError`, to `ReferencesLib`. Add `test_kept_errors_keep_their_types` for all four, `test_iteration_by_index_ends_at_index_error`, `test_a_subclass_of_a_kept_error_goes_by_the_built_in_type` and the Robot test `A Sequence Without __iter__ Is Used By Index`. Verify the failures in copies that map only the first three types and that send the own name of a subclass.
- [x] 5.2 Count as methods only routines that can be called and class methods, so that a descriptor without `__set__` such as a cached property is read as an attribute (design decision 2). Add a plain descriptor to the test class of `test_the_methods_of_a_class_are_those_that_can_be_called`, the descriptor `computed` with `Cart.size` to `references_types.py`, and the Robot test `A Computed Attribute Is Read As A Value`. Verify the failures in a copy that takes every routine.
- [x] 5.3 Say in the protocol and library pages, the guide and design decision 4 that `iter` gives an iterator that pickle copies as a copy with pickles, and a generator as a reference.
- [x] 5.4 Let `==` and `!=` with a value that cannot be sent give `NotImplemented` (design decision 3). Add `test_comparing_with_a_value_that_cannot_travel_is_by_identity` and the Robot test `A Remote Object Is Not Equal To A Value That Cannot Travel`. Verify the failures in a copy that lets the failure of encoding through.
- [x] 5.5 Give `RemoteMethod` a `__reduce_ex__` that raises a `TypeError` (design decision 6). Add `test_a_method_of_a_remote_object_does_not_travel`, the keyword `Take Anything` without a type, and the Robot test `A Method Of A Remote Object Does Not Travel`. Verify the failures in a copy without it.
- [x] 5.6 Add `kwargs` to `OperationParams`, which only `call` takes; the server refuses them for another operation with `-32602` (design decision 3). Add `Greeter` to `ReferencesLib`, `test_calling_a_remote_object_takes_named_arguments`, `test_call_takes_named_arguments`, `test_named_arguments_of_another_operation_are_refused` and the Robot test `A Callable Remote Object Takes Named Arguments`. Verify the failures in copies that drop them on the client and on the server, and that let any operation take them.
- [x] 5.7 Give `slice` a typed form in the value format, an array of start, stop and step, so that `${seq}[1:]` slices on the server also without pickles. Give `references_types.Cart` a `__getitem__`. Add `slice` to `BUILT_IN_VALUES`, `test_a_slice_names_its_type_without_pickles`, `test_a_slice_travels_without_pickles` on the client and the server, and the Robot test `A Remote Sequence Is Sliced Without Pickles`, and list `slice` among the forms on the protocol page. Verify the failures in a copy without it.
- [x] 5.8 Add the traceback of the server as a note to the exceptions of `OBJECT_ERRORS` (design decision 6). Add `test_the_traceback_of_the_server_is_a_note_of_a_kept_error` and the Robot test `The Traceback Of The Server Is In The Log Of An AttributeError`, which calls the method with `Call Method` at the log level `DEBUG`. Verify the failures in a copy without the note.
- [x] 5.9 Let getting a method of a remote object of a session that has ended fail as reading an attribute does (design decision 6). Check it in `test_a_request_of_an_ended_session_raises_type_error_without_a_request` and in the Robot test `Get A Method Of The Cart Of The Ended Session` of `ended_session.robot`. Verify the failures in a copy without the check.
- [x] 5.10 Verify that each new Robot test fails in a copy of the client, the protocol package or the server without its part of the review follow-up, and run the integration checks of section 4 again.

## 6. Second review follow-up

- [x] 6.1 Give a form only for a declared class that is itself a kind with a form (design decision 9). Add `test_a_declared_subclass_of_a_kind_with_a_form_travels_as_without_its_type`, with a subclass of `float` and `Counter`. Verify the failures in a copy without the check.
- [x] 6.2 Apply the rule of `tuple[A, B]` in the check of `decode` only to tuple types (design decision 9). Add `test_a_tuple_passes_the_check_of_a_sequence_of_its_items`. Verify the failures in a copy with the old rule.
- [x] 6.3 Release the references of a result that the client does not decode in full, or not at all (design decision 9): `References.unread`, `ValueFormat.references_in` with `_ReferenceReader` for pickles, and the shield of the client's requests. Add `Delayed` to the fake server, `test_the_references_that_decoding_does_not_reach_are_unread`, `test_references_in_finds_the_references_of_a_pickle_without_importing`, `test_the_references_of_a_return_value_that_fails_to_decode_are_released`, `test_the_references_of_a_cancelled_keyword_call_are_released`, `test_the_references_of_an_interrupted_object_request_are_released`, the keywords `Open Cart With A Server Only Value` and `Live Server Only Carts` to `ServerOnlyLib`, and the Robot test `A Return Value That Fails To Decode Releases Its Objects`. For a result that arrives after a timeout of Robot Framework interrupted an object request, `test_the_references_of_an_interrupted_object_request_are_released` interrupts the wait before and after the result arrives, as on Windows, and the Robot test `A Result That A Timeout Gives Up Releases Its Objects` runs the nested suite `timeout.robot` with `Factory` of `ReferencesLib`, whose method makes a `ThreadBound` late. A timeout of Robot Framework does not cancel a keyword call of JsonRpcRemote yet, so only `test_the_references_of_a_cancelled_keyword_call_are_released` covers that path. Verify the failures in copies that release nothing on a failure, that do not read pickles, that do nothing in `unread`, that do not shield the requests, and that neither cancel an interrupted object request nor release its result.
- [x] 6.4 Drain the log messages after an object request only in `LOGGING_THREADS` (design decision 9). Add `test_server_messages_wait_when_a_remote_object_is_used_in_another_thread`. Verify the failures in a copy that drains in any thread.
- [x] 6.5 Keep the caches by class in `weakref.WeakKeyDictionary`s (design decision 9). Add `test_the_caches_by_class_let_their_classes_go`. Verify the failures in copies with a plain dict for each of the three.
- [x] 6.6 Run the integration checks of section 4 again.

## 7. Paths between operating systems

- [x] 7.1 Pickle `PosixPath` and `WindowsPath` as `pathlib.Path` of their form with `/`, through `_PathPickler` for every pickle of the protocol package (design decision 10). Add `test_a_path_in_a_pickle_is_a_path_of_any_system`, without and with references, which reads the globals of the pickle. Say on the protocol page and in the guide that a path travels in a pickle as a path of the receiver's system. No Robot test: the behavior shows only between two operating systems. Verify the failures in copies without the reducers, with `_Pickler` on pickle's own pickler, and with `pickle.dumps` for a value without references; and check a path with and without pickles between the Windows VM, macOS and Linux, which failed with pickles before.

## Workflow follow-up

- Run PlatynUI's BareMetal library with `use_mock=True` behind `robot-jsonrpcremote-server --stdio`, and check its documented uses: `${el.name}`, `${el.role}`, `${attr.value}`, `${attr.owner()}`, `IF ${el}` and `FOR ... IN @{el.children()}`.
- Archive the change after `add-remote-object-references` is archived, since it modifies that change's requirements.
