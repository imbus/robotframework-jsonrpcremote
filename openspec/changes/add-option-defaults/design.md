# Design

## Context

See proposal.md for the motivation and the table of the variables, and specs/client/spec.md for the requirements.

`JsonRpcRemote.__init__` takes the six options as keyword arguments with built-in defaults and converts them first, before it connects: the times with `_time_option(name, value)`, whose errors name the option, the scope with `_scope_option(value)` through Robot Framework's `TypeInfo`. `rpc_pickles` and `rpc_client_scopes` are used as Robot Framework converted them by their type hints. Robot Framework creates the client object once per distinct import and keeps it by the arguments of the import, for all suites of the run.

The server reads its variables as defaults of `argparse` in `__main__.py`. For its truth values, it takes the texts that Robot Framework converts to a boolean in English, and refuses others.

The design was tried as a prototype on a copy of the client, with draft versions of the tests below, and the existing tests of the client pass with it.

## Goals / Non-Goals

**Goals:**

- One place outside the suites for the options of all imports of a run.
- The same texts as in an import and, for the two shared variables, as on the server.

**Non-Goals:**

- Defaults for `uri`, `library_name` or the arguments of the remote library.
- Changing the options of an import during the run.

## Decisions

### 1. Environment variables, named as those of the server

The variable of an option is `ROBOT_JSONRPC_` and the name of the option without `rpc_`, in upper case. The server uses the same prefix, and `ROBOT_JSONRPC_PICKLES` and `ROBOT_JSONRPC_CLIENT_SCOPES` mean the same on both sides: whether this side takes part in pickles and in following the scopes. A server that the client starts with a `pipe:` or `stdio:` URI inherits the environment, so one variable turns the feature off on both sides there, with the same result as turning it off on one.

A project sets them once, with RobotCode in the `[env]` table of its `robot.toml` (tried), or in the shell or the CI job.

Alternatives:

- **Robot Framework variables with fixed names:** Robot Framework keeps a library by the arguments of its import. A second suite with the same import and another value of the variable would silently get the options of the first suite.
- **A dictionary variable in each import,** `&{RPC}`: works today, but every import has to name it.
- **The options of the first import for the later ones:** they would depend on the order of the imports and suites.

### 2. `None` in the signature stands for "not given"

The six options get the default `None`, and their type hints a `| None`. `__init__` resolves each with one function, `_option(name, value, default, convert)`: the value of the import if there is one, else the text of the environment variable, else the built-in default. Reading the environment there, and not in the signature at the import of the module, keeps the built-in defaults and the environment apart in error messages, and Libdoc does not show values of the machine on which it ran.

Libdoc then shows `None` for the options. The reference JsonRpcRemote arguments names the built-in defaults and the variables.

### 3. One converter per kind of option, which names the source of the value

`_time_option`, `_scope_option` and a new `_truth_option` take the name that their errors show: that of the option for a value of the import, that of the environment variable for its text. `_truth_option` converts with Robot Framework's `TypeInfo` for `bool` and refuses what stays a text. It gives `False` for `none`, as the server does. It also converts a text that a library built on the client passes from Python, where `rpc_pickles="no"` counts as true today, and takes a number as Python takes it, since Robot Framework passes `${0}` and `${1}` through unchanged.

`None` in an import, also from the text `none`, counts as not given, as in many libraries: the option takes its variable or its default. In a variable, `none` turns `ROBOT_JSONRPC_PICKLES` and `ROBOT_JSONRPC_CLIENT_SCOPES` off, since the server reads the same variables so. A private marker for "not given" instead of `None` would keep `none` in an import as off, but Libdoc would show its type for six options; found by the review of the implementation.

The check that the retry interval is greater than 0 with connect retry compares two options, which may come from different places, so its message goes on naming the option `rpc_connect_retry_interval`.

## Risks / Trade-offs

- [A variable in the environment changes the behavior of suites that do not mention it] → That is its purpose. An error names the variable, and the reference lists all of them in one table.
- [A suite that sets a variable with `Set Environment Variable` changes nothing for an import that Robot Framework made before with the same arguments, also in another suite, since it keeps that import for the run] → The reference says so, and that the variables are set before the run.

## Migration Plan

None.
