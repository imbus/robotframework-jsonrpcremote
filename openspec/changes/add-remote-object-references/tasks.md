# Tasks

Every new test is run against a copy of the package without the part of the change that it covers, and must fail there. The task names that copy. A copy on `PYTHONPATH` wins over the editable install, also for the server processes that the tests start. Robot suites that pin behavior that stays pass before and after; they run in the integration checks.

The unit tests use the types of `tests/value_types.py`, extended by this change:

- `Cart`, a plain class that holds a `threading.Lock` and a list of items, with `__repr__` giving `<Cart with N items>`;
- `BadRepr`, a class like `Cart` whose `__repr__` raises;
- `SlottedCart`, a class with `__slots__` and no `__weakref__`, so that it allows no weak references, which holds a lock and counts in a class attribute how many of its objects `__del__` has deleted;
- `Notebook`, a plain class that pickle can copy, and `SpecialNotebook(Notebook)`;
- `Holder`, a dataclass with one field `item: Any`;
- `Session`, a dataclass with one field `name: str`;
- `ThreadBound`, a class that remembers the thread that made it and records in a class attribute each use of its method and each `__del__` that happens in another thread.

Tests of releasing on the client run `gc.collect()` before they check, because Robot Framework frees ended variable scopes only through the cyclic garbage collector (design, Context); `atests/resources/GarbageLib.py` gives the Robot suites a keyword `Collect Garbage` for that.

## 1. References in the protocol package

- [ ] 1.1 In `packages/protocol/src/robot_jsonrpcremote_protocol/values.py`, add the reference form and the decoding of references (design decisions 1 and 4):
  - the marker `REF_KEY = "__ref__"`, which joins the markers of `_has_marker`;
  - an optional field of `ValueFormat` for the session's references, with the interface that design decision 1 gives;
  - decoding of `__ref__` before `__type__` and before any declared type, also inside lists, dicts and typed values, and inside pickles through `persistent_load`;
  - a subclass of `ValueError` for a reference that the session does not hold.

  In `tests/protocol/test_protocol_values.py`, with a server-side test double of the references, add:
  - `test_a_reference_from_the_server_carries_type_and_repr`;
  - `test_a_reference_with_a_failing_repr_names_its_class`, with `BadRepr`;
  - `test_a_reference_to_the_server_needs_only_its_text`, with extra keys that are ignored;
  - `test_a_dict_with_the_reference_key_is_pickled`, which decodes back to `{"__ref__": "x"}`;
  - `test_a_reference_decodes_to_its_object_for_a_declared_type`, for `value_types.Cart | None`;
  - `test_decoding_a_reference_that_the_session_does_not_hold_fails`, whose `ValueError` says that the session holds no such object.

  No Robot test: client and server use references from groups 2 and 3 on, whose Robot tests are those of 3.5. Verify the failures in copies that let a dict with `__ref__` through as plain JSON, that decode `__ref__` after the declared type, and that return the raw reference for an unknown text.
- [ ] 1.2 Add the rule for which objects travel as references (design decision 2): classes kept by reference, matched by `type_name()` over the class and its bases; the cheap check with `__reduce_ex__`; the fast and the slow pass with persistent IDs when pickles are agreed; the trial pickling without pickles; a JSON reference for a top value that is itself a reference; and the same text for the same object while it is kept. In `tests/protocol/test_protocol_values.py`, add:
  - `test_an_object_that_holds_a_lock_is_a_reference_with_pickles` and `test_an_object_that_holds_a_lock_is_a_reference_without_pickles`, with `Cart`;
  - `test_an_object_of_an_extension_type_is_a_reference_for_its_declared_class`, with a `threading.Lock` for its own type;
  - `test_an_object_without_weak_references_is_a_reference`, with `SlottedCart`, which decodes on the server to the same object;
  - `test_a_lambda_is_a_reference_when_references_are_kept`;
  - `test_an_object_that_pickle_can_copy_travels_as_before`, with `Notebook`: a pickle with pickles, a `TypeError` without;
  - `test_without_keeping_references_an_object_with_a_lock_fails_as_before`, for both agreements: pickle's error with pickles, a `TypeError` that names `value_types.Cart` without;
  - `test_a_class_kept_by_reference_is_a_reference_although_pickle_can_copy_it`, `test_a_subclass_of_a_class_kept_by_reference_is_a_reference` and `test_a_dataclass_kept_by_reference_is_a_reference_for_its_declared_type`, with `Notebook`, `SpecialNotebook` and `Session`;
  - `test_a_reference_in_a_list_without_pickles_is_json`;
  - `test_a_reference_in_a_list_with_pickles_decodes_to_a_remote_object`, with a client-side test double;
  - `test_a_reference_in_a_tuple_without_pickles` and `test_a_reference_in_a_field_of_a_dataclass`, with `Holder`;
  - `test_a_reference_in_a_pickle_is_a_persistent_id`, for `(cart, Point(x=1, y=2))`, which decodes on the server to the same `cart` and an equal `Point`;
  - `test_the_same_object_gets_the_same_reference`, with and without pickles, and `test_equal_objects_get_different_references`;
  - `test_a_value_that_pickles_today_is_pickled_once`, which counts the calls of a `__reduce_ex__` of a picklable object in a list.

  Keep `test_a_value_that_cannot_be_pickled_names_it` and `test_an_object_of_an_unsupported_class_cannot_travel_without_pickles` as they are; they now run without references. No Robot test, for the reason of 1.1. Verify the failures in copies:
  - that skip the cheap check;
  - that skip the slow pass;
  - that take an object without a form apart instead of keeping it whole, where `Holder(item=cart)` with pickles still passes but `Cart` holding its lock gives a copy;
  - that ignore base classes;
  - that issue a new text for every encoding;
  - that pickle a value that pickles today twice.
- [ ] 1.3 In `packages/protocol/src/robot_jsonrpcremote_protocol/__init__.py`, add `RELEASE_REFERENCES_NOTIFICATION = "robot/release_references"`, the params `ReleaseReferencesParams` with `references: list[ReleasedReference]` and `ReleasedReference` with `ref: str` and `count: int`, and the notification in the server's definition (design decision 6). In `tests/protocol/test_protocol.py`, add `test_release_references_is_a_notification_of_the_server` and `test_release_references_params_read_and_write_as_json`, with the form of the protocol scenario. No Robot test, for the reason of 1.1. Verify the failures in copies that declare it as a request and that name the fields differently.
- [ ] 1.4 Update `docs/src/content/docs/reference/protocol.mdx`:
  - under Values: the reference form, which objects travel as references, references inside other values and as persistent IDs inside pickles, and `__ref__` among the markers;
  - under Methods and the data structures: `robot/release_references` with its params, how the client counts results and when it sends the notification, and that a server that sends references accepts it.

  Review `values.py` and `__init__.py` against the page.

## 2. Remote objects in the client

- [ ] 2.1 In `src/JsonRpcRemote/__init__.py`, add the public class `RemoteObject` and the client-side references of a `_Session`, and decode references in return values (design decision 7). Give `tests/fake_server.py` a way to answer a call with given raw JSON, and keep the notifications it gets, in order with the calls. In `tests/client/test_client_values.py`, add:
  - `test_a_reference_becomes_a_remote_object`;
  - `test_a_reference_for_a_declared_class_that_is_not_installed_is_no_failure`, for the return type `notinstalled.Cart`;
  - `test_references_in_a_list_and_in_a_pickle_become_remote_objects`;
  - `test_a_remote_object_shows_the_repr_from_the_server`, for `str()` and `repr()`;
  - `test_the_same_reference_gives_the_same_remote_object` and `test_different_references_are_not_equal`;
  - `test_a_copy_of_a_remote_object_is_the_object_itself`, for `copy.copy` and `copy.deepcopy` of a dict that holds one;
  - `test_reading_an_attribute_of_a_remote_object_names_the_class_and_the_server`;
  - `test_pickling_a_remote_object_outside_its_session_fails`.

  No Robot test here: a Robot test needs the server of group 3; the Robot tests of 3.5 cover the logging, equality, copying and the attribute. Verify the failures in copies that decode references by the declared type, that make a new remote object per decoding without equality, and whose `__getattr__` is missing.
- [ ] 2.2 Encode remote objects in arguments as their references, as JSON and as persistent IDs inside pickles, and fail a call with a remote object of another session before it is sent (design decision 7). In `tests/client/test_client_values.py`, add:
  - `test_a_remote_object_travels_back_as_its_reference`, also inside a list, with and without pickles, as the fake server sees the params;
  - `test_a_remote_object_inside_a_pickled_argument_is_a_persistent_id`, for a tuple;
  - `test_a_remote_object_of_an_ended_session_fails_before_it_is_sent`;
  - `test_a_remote_object_of_another_import_fails_before_it_is_sent`.

  For the last two, the fake server gets no call. In `tests/client/test_client_connect_retry.py`, add `test_a_remote_object_from_before_a_reconnect_belongs_to_an_ended_session`. No Robot test here, for the reason of 2.1; 3.5 has `rpc_scope=TEST` and two imports. Verify the failures in copies that send a remote object of any session, that cannot tell an ended session from another import, and whose pickler has no `persistent_id`.
- [ ] 2.3 Release references (design decision 6):
  - count each text once per decoded result, in a count that belongs to the remote object, not to the text;
  - register `weakref.finalize` with `atexit=False` for each remote object;
  - in its callback, move the text and the object's count into pending releases under a reentrant lock, and schedule a flush on the session's loop with `loop.call_soon_threadsafe` if none is scheduled;
  - flush the pending releases as one `robot/release_references`, and flush again before each request;
  - drop releases for a session that has ended or whose loop is closed.

  In `tests/client/test_client_values.py`, add:
  - `test_a_collected_remote_object_is_released_without_another_call`, where the fake server gets the notification while the suite makes no call;
  - `test_a_pending_release_goes_out_before_the_next_request`, where the fake server sees the notification before the request, also when the flush on the loop has not run yet;
  - `test_a_remote_object_collected_in_another_thread_is_released`;
  - `test_the_release_counts_each_result_once`, for a reference in two results, count `2`, and one that occurs twice in one result, count `1`;
  - `test_releases_that_are_pending_together_go_in_one_notification`, for three references collected while the loop is busy;
  - `test_a_remote_object_that_is_still_held_is_not_released`;
  - `test_a_reference_that_arrives_again_after_its_release_starts_a_new_count`;
  - `test_no_release_is_sent_for_an_ended_session`;
  - `test_a_new_remote_object_while_the_old_one_is_collected_keeps_its_own_count`, where the callback of the old object runs in another thread while a result with the same text is decoded, and the release carries the old count only;
  - `test_a_callback_in_the_thread_that_holds_the_lock_does_not_deadlock`, where a remote object dies while the client decodes a result.

  No Robot test here, for the reason of 2.1; 3.5 shows the release from a local variable, of a return value that is not assigned, and a suite variable that stays. Verify the failures in copies:
  - that count every occurrence;
  - that keep one count per text;
  - whose lock is not reentrant;
  - that send only before the next request;
  - that do not flush before a request;
  - that send from the callback itself, where the test with another thread fails;
  - that keep the count of a released reference.
- [ ] 2.4 Add the library option `rpc_collect_garbage: bool = False` (design decision 7): it is not forwarded to the remote library. `_end_test` and `_end_suite` run `gc.collect()` when it is true and the session holds remote objects. In `tests/client/test_client_values.py`, with `gc.collect` replaced by a recorder, add:
  - `test_rpc_collect_garbage_collects_at_the_end_of_a_test_and_a_suite`;
  - `test_by_default_the_client_collects_no_garbage`;
  - `test_rpc_collect_garbage_collects_nothing_without_remote_objects`;
  - `test_rpc_collect_garbage_takes_robot_truth_texts`, for `yes` and `no`;
  - `test_rpc_collect_garbage_is_not_forwarded`, with a named init argument next to it.

  The Robot test is `A Test Variable Is Released When Its Test Ends With rpc_collect_garbage` of 3.5. Verify the failures in copies that collect without the option, that collect while the session holds no remote objects, and that forward the option.
- [ ] 2.5 Update `docs/src/content/docs/reference/library.mdx`:
  - under Keyword arguments and return values: a returned object that stays on the server is a `RemoteObject`; what it shows in the log; that it travels back to keywords of its own session only; that its attributes stay on the server; and that the server keeps the object as long as the suite can reach the remote object;
  - under Options of the client: `rpc_collect_garbage`, when Robot Framework's variables of an ended keyword or test are freed, and when to turn the option on.

  Review the client against the page.

## 3. Objects that the server keeps

- [ ] 3.1 In `packages/server/src/robot_jsonrpcremote_server/_endpoint.py`, give each `RobotServerEndpoint` the references of its connection (design decision 5): the entries that hold their objects strongly with their counts, the two maps, the prefix per session, and wiring into the `ValueFormat` of `initialize`. Only the runner thread touches them, so they need no lock, and the code around them builds no reference cycle (design decision 2). Count each result once, only after it is fully encoded. In `handle_client` of `__main__.py`, submit a command to `_command_queue` that drops all entries when the connection ends, before `finalize_all()` submits the finalizers. Add `atests/libraries/ReferencesLib.py` and `atests/libraries/references_types.py`, with the keywords and types that 3.5 lists. Add:
  - in `tests/server/test_endpoint.py`, against the stub context: `test_the_objects_of_a_session_are_dropped_before_its_libraries_are_finalized`, with a weak reference to the object and a stub context that records the order; `test_no_object_is_kept_after_the_connection_ended`; `test_a_result_that_fails_to_encode_counts_no_reference`; and `test_a_dropped_object_goes_without_the_cyclic_collector`, with the garbage collector turned off, where the count of deletions of `SlottedCart` goes up as soon as its entry goes;
  - in `tests/server/test_server_end_to_end.py`, against the real server with `ReferencesLib`: `test_a_returned_object_comes_back_as_the_same_object`; `test_an_object_that_only_the_server_holds_stays_usable`; `test_an_object_without_weak_references_comes_back_as_the_same_object`; `test_a_global_library_gives_each_client_its_own_reference`, which ends one client and uses the reference of the other; and `test_a_thread_bound_object_is_used_released_and_dropped_in_its_thread`, with `ThreadBound`: one object is passed back and released, another is still held when the connection ends, and `ThreadBound` records no use and no deletion in another thread.

  Verify the failures in copies that keep the objects by weak references, where the object without weak references cannot be kept at all, that keep them in one map for all connections, that drop them in the thread of the event loop, where `ThreadBound` records a deletion in another thread, that drop them after `finalize_all()` or not at all, that hold the entries of a result in a recursive closure, and that count a result before it is encoded.
- [ ] 3.2 Handle `robot/release_references` (design decision 6): its handler submits the release to `_command_queue` of `RobotRemoteContext` before its first `await`; the runner lowers the counts, drops the entries that reach zero, and ignores texts that the session does not hold. Add:
  - in `tests/server/test_endpoint.py`: `test_a_release_drops_an_object_sent_once`, with a weak reference; `test_a_release_drops_an_object_without_weak_references`, with `SlottedCart`, whose count of deletions goes up; `test_an_object_sent_twice_survives_one_release`; and `test_an_unknown_release_is_ignored`;
  - in `tests/server/test_server_end_to_end.py`, with a raw client: `test_an_object_returned_again_after_it_was_dropped_gets_a_new_reference`; and `test_a_release_waits_for_the_call_that_came_before_it`. In the latter, `Wait A Moment` of `ReferencesLib` keeps the runner busy while the client sends a call with the reference and then its release; the call gets the object, and afterwards the object is gone.

  Verify the failures in copies that apply the release on the event loop, that drop on the first release, and that fail on an unknown text.
- [ ] 3.3 In `_runner.py`, let `_decode_arguments` replace references with their objects before Robot Framework converts the arguments, and answer a reference that the session does not hold with `-32602` and `Argument '<name>' refers to no object that this session holds.`, not through the path for types that Robot Framework converts itself (design decision 5). In `tests/server/test_server_end_to_end.py`, add:
  - `test_an_unknown_reference_is_refused_before_the_keyword_runs`;
  - `test_a_reference_of_another_session_is_refused`, with two clients;
  - `test_a_dropped_reference_is_refused`;
  - `test_a_library_converter_gets_the_original_object`, with the converter of `ReferencesLib`.

  Verify the failures in copies that decode references after Robot Framework's conversion, and that hand an unknown reference to Robot Framework.
- [ ] 3.4 In `__main__.py`, add the repeatable option `--by-reference CLASS` and `ROBOT_JSONRPC_BY_REFERENCE`, with names separated by commas, and pass the names to the endpoints (design decision 3). In `tests/server/test_server_cli.py`, next to the tests of `ROBOT_JSONRPC_BIND`, add:
  - `test_by_reference_is_repeatable`;
  - `test_by_reference_from_the_environment`;
  - `test_command_line_takes_precedence_for_by_reference`;
  - `test_a_by_reference_name_without_a_module_is_a_usage_error`, with exit code 2, without a traceback, and a message that names `Notebook`.

  In `tests/server/test_server_end_to_end.py`, add `test_an_object_of_a_class_named_by_reference_is_a_reference`, with `ReferencesLib`'s notebook. Verify the failures in copies that keep only the last option, that read the variable as one name, and that accept a name without a module.
- [ ] 3.5 Add the Robot tests of the round trip, with the libraries that 3.1 added:
  - **`atests/libraries/references_types.py`**, on the module search path of client and server, with `Cart`, which holds a lock, `Notebook`, which pickle can copy, and `CartRef`, a type that the library's converter makes from a text or a `Cart`.
  - **`atests/libraries/server_only/ServerOnlyTypes.py`**, extended by a class that holds a lock, which the client cannot import, and **`atests/libraries/server_only/ServerOnlyLib.py`**, extended by `Open Server Only Cart`, declared with that class.
  - **`atests/libraries/ReferencesLib.py`**, which keeps only weak references to the carts it makes, with these keywords:
    - `Open Cart`, `Add Item`, `Count Items` and `Same Cart`, declared with `Cart`;
    - `Live Carts`, the number of its carts that are still alive;
    - `Open Slotted Cart`, which returns an object of a class with `__slots__` and no `__weakref__`, and `Count Slotted Items`, which takes it;
    - `Open Carts`, which returns a list, and `Open Two Carts`, which returns a tuple;
    - `Cart Name From Ref`, which takes a `CartRef` through the library's converter;
    - `Open Notebook`, which returns a `Notebook`;
    - `Open Thread Bound`, `Use Thread Bound` and `Thread Violations`, with a class like `ThreadBound` of the unit tests;
    - `Wait A Moment`, for 3.2.

    Add it to the libraries of `atests/__init__.robot`.
  - **`atests/resources/GarbageLib.py`**, with `Collect Garbage`, which runs `gc.collect()` on the client.
  - **The new suite `atests/values/references.robot`**, with these tests:
    - `A Returned Object Comes Back As The Same Object`: `Open Cart`, `Add Item` twice, `Count Items` gives `2`, and `Same Cart` passes;
    - `A Remote Object Shows The Repr Of The Server In The Log`, checked through `atests/resources/LogCapture.py`;
    - `The Same Object Gives Equal Remote Objects` and `Different Objects Are Not Equal`;
    - `A Copied Dictionary Holds The Same Remote Object`, with `Copy Dictionary` and `deepcopy=True`;
    - `Reading An Attribute Fails With A Clear Message`, for `${cart.items}`;
    - `A List Of Remote Objects Goes Through A FOR Loop` and `Two Returned Objects Unpack Into Two Variables`;
    - `An Object Without Weak References Travels And Comes Back`, with `Open Slotted Cart` and `Count Slotted Items`;
    - `A Cart In A Local Variable Is Released After Its Keyword`: a user keyword opens a cart into a local variable, `Collect Garbage` runs, and `Live Carts` afterwards gives what it gave before;
    - `A Cart That Is Not Assigned Is Released`, the same for `Open Cart` without an assignment;
    - `A Cart Returned By A User Keyword Stays`: `Live Carts` counts it, and `Add Item` works on it;
    - `A Cart In A Suite Variable Stays For The Next Test`: set with `VAR ... scope=SUITE` in one test, used with `Count Items` in the next, also after `Collect Garbage`;
    - `A Test Variable Is Released When Its Test Ends With rpc_collect_garbage`, with its own import with `rpc_collect_garbage=True` and without `Collect Garbage`: `Live Carts` in the next test gives what it gave before the first;
    - `A Thread-Bound Object Stays Usable`, with `Open Thread Bound`, `Use Thread Bound`, `Collect Garbage` and `Thread Violations`, which gives none;
    - `A Declared Class That Is Not Installed On The Client Is No Failure`, with `Open Server Only Cart`, against a server of its own whose module search path also holds `atests/libraries/server_only`, as `atests/library/server_only_library.robot` starts one;
    - `A Library Converter Gets The Original Object`;
    - `References Travel Without Pickles`, with its own import with `rpc_pickles=False`;
    - `References Travel From A Server Without Pickles`, against a server of its own started with `--no-pickles`, with `Open Two Carts` and `Add Item`;
    - `A Remote Object Of An Ended Session Fails`, with its own import with `rpc_scope=TEST`, a suite variable and a second test;
    - `A Remote Object Of Another Import Fails`, with two aliases of the same library;
    - `A Class Named By Reference Travels As A Reference`, against a server of its own started with `--by-reference references_types.Notebook`, through a new argument `by_reference` of `Start Jsonrpc Server` in `atests/resources/ServerControl.py`.

  Verify that the suite fails against the unchanged code, and that each test fails in the copy of the task that its behavior comes from: 1.2, 2.1, 2.2, 2.3, 2.4, 3.1, 3.2, 3.3 or 3.4.
- [ ] 3.6 Update the documentation of the server and the guide:
  - In `docs/src/content/docs/reference/server.mdx`, describe `--by-reference` and `ROBOT_JSONRPC_BY_REFERENCE`, including that the names are matched against the class and its base classes, without importing them; and that references need no pickles, that with `--no-pickles` the server unpickles nothing, and that it only pickles its own objects to decide what stays on the server.
  - In `docs/src/content/docs/guides/values-and-types.mdx`, add the section "Objects that stay on the server": which objects stay, what the suite gets, how long the server keeps them, with examples of a local variable, a returned value and a suite variable, when `rpc_collect_garbage` helps, that references work with pickles turned off, and `--by-reference`. It comes with a runnable example `docs/examples/references/`, with `Shop.py`, whose `Cart` holds a lock and whose `Notebook` is kept with `--by-reference`, and `cart.robot`, and with the commands of the page in `tests/docs/test_docs_examples.py`.
  - In `README.md` and `docs/src/content/docs/why-jsonrpcremote.mdx`, list objects that stay on the server among the features and in the comparison with the Remote library.
  - In `docs/src/content/docs/roadmap.mdx`, list references as available.

  Review the implementation against the pages.

## 4. Integration checks

- [ ] 4.1 Run `uv run ruff check .`, `uv run ruff format --check .` and `uv run mypy`, and verify that they pass.
- [ ] 4.2 Run `uv run --all-packages pytest` and `uv run --all-packages robotcode run`, and verify that all unit tests and all Robot suites pass, `atests/values/pickled_values.robot` and `atests/values/value_format.robot` unchanged among them.
- [ ] 4.3 Run `npm run build` in `docs/` and `uv run --all-packages pytest tests/docs/test_docs_examples.py`, and verify that the site builds without broken links and that the examples run, the new example `docs/examples/references/` among them.

## Workflow follow-up

- Run PlatynUI's BareMetal library with `use_mock=True` behind `robot-jsonrpcremote-server --stdio`, as found when this change was planned. `Wait Until Exists`, `Query` and `Get Element At Point` should return remote objects that `Pointer Click` and `Get Attribute Value` accept. `Get Pointer Position` should return a remote object too, since `platynui_native.Point` supports no pickling yet. Once PlatynUI adds that support on its own, it should travel as a value, so that `${pos.x}` works.
- Mirroring Robot Framework's variable scopes on the server is a change of its own (see the design's non-goals).
- The reference cycle of Robot Framework's `Variables` (`robot/variables/variables.py:34`, `robot/variables/finders.py:37`) could be reported to Robot Framework; without it, ended scopes would go without a collection.
- Archive the change after review.
