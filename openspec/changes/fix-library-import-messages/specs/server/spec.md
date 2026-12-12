## ADDED Requirements

### Requirement: Warnings and errors of a library import reach the importing client

While the server imports a library for a client, it SHALL send the warnings and errors that Robot Framework logs, those of the library and those of Robot Framework about the library, to that client with `robot/log` before it answers the import, also when the import fails, and to no other client. It SHALL NOT send the messages of an import below `WARN`.

#### Scenario: A warning in the constructor

- **WHEN** a library logs the warning `no configuration found` in its constructor, and a client imports it
- **THEN** the client gets `robot/log` with the level `WARN` and the message `no configuration found` before the answer to the import

#### Scenario: A warning at the import of the module

- **WHEN** the module of a library logs a warning when Python imports it, and a client imports the library
- **THEN** the client gets the warning before the answer to the import

#### Scenario: A keyword that Robot Framework cannot create

- **WHEN** a library `BrokenKeywordLib` has a keyword whose embedded argument has a pattern that is no valid regular expression, and a client imports it
- **THEN** the client gets `robot/log` with the level `ERROR` and a message that starts with `Error in library 'BrokenKeywordLib': Adding keyword`, before the answer to the import

#### Scenario: Messages below WARN

- **WHEN** a client that reported the log level `DEBUG` imports a library that logs an INFO and a DEBUG message in its constructor
- **THEN** the client gets neither of them, nor Robot Framework's own messages about the import, such as `Imported library`

#### Scenario: An import that fails

- **WHEN** the constructor of a library logs a warning and then raises an exception, and a client imports the library
- **THEN** the client gets the warning before the error that answers the import

#### Scenario: Only the importing client

- **WHEN** two clients use a server started with `--no-session-processes`, and one of them imports a library that logs a warning in its constructor
- **THEN** only that client gets the warning

### Requirement: A library import creates no more instances than a local import does

The server SHALL import a library under the token of the session without creating an instance of the library for that token or for a test scope of the import, so that one import creates the instances that an import in the settings of a local suite creates: those with which Robot Framework finds the keywords and the listeners, and the one that the keywords of the session use.

#### Scenario: A library with the scope TEST

- **WHEN** a client imports a library with the scope `TEST` whose constructor counts its calls, and calls a keyword of it twice
- **THEN** the constructor has run twice, and both calls run in the same instance

#### Scenario: A library with the scope SUITE

- **WHEN** a client imports a library with the scope `SUITE` whose constructor counts its calls
- **THEN** the constructor has run twice

#### Scenario: A library with the scope GLOBAL

- **WHEN** a client imports a library with the scope `GLOBAL` whose constructor counts its calls
- **THEN** the constructor has run once

#### Scenario: The listener of a library with the scope TEST

- **WHEN** a client imports a library with the scope `TEST` that has a listener with `end_test` and whose constructor counts its calls, and reports the end of a test
- **THEN** the constructor has run three times, and the listener hears the end of the test

#### Scenario: A GLOBAL library in one execution

- **WHEN** two clients import a library with the scope `GLOBAL` with the same arguments from a server started with `--no-session-processes`
- **THEN** the constructor has run once, and both clients use that instance
