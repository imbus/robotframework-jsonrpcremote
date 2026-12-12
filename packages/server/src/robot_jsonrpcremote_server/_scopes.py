"""The client's scopes in the Robot Framework execution of a session: its variable scopes and its library listeners.

Everything here runs in the runner thread, in order with the keyword calls of the session.
"""

import datetime
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from robot import result, running
from robot.conf import RobotSettings
from robot.variables import VariableAssignment, Variables
from robot.variables.scopes import VariableScopes

from robot_jsonrpcremote_protocol import EndScopeParams, ScopeKind, ScopeStatus, StartScopeParams

# The message of the scopes that are still open when the session ends.
SESSION_ENDED = "The session of the client ended before this scope."


class _ClientSuiteResult(result.TestSuite):
    """The result of a suite of the client: it has no tests on the server, so its status is the one reported."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.reported_status = "PASS"

    @property
    def status(self) -> Any:
        return self.reported_status


class _ClientKeywordCall(running.Keyword):
    """The call of a user keyword of the client: its source is where the client called it."""

    def __init__(self, *args: Any, reported_source: str | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.reported_source = Path(reported_source) if reported_source else None

    @property
    def source(self) -> Path | None:
        return self.reported_source


@dataclass
class _OpenScope:
    """A scope of the client that started on the server and has not ended."""

    id: str
    kind: ScopeKind
    # The variable scope that VariableScopes made for it.
    variables: Variables
    # Robot Framework's model objects of the scope, for the listeners.
    data: Any
    result: Any
    implementation: Any = None


def _now() -> datetime.datetime:
    # Robot Framework's results carry naive local times, as its own start and end times are.
    return datetime.datetime.now()  # noqa: DTZ005


def _time(text: str | None) -> datetime.datetime | None:
    if not text:
        return None
    try:
        return datetime.datetime.fromisoformat(text)
    except ValueError:
        return None


class ClientScopes:
    """The client's scopes in the session's execution.

    When the session starts, it makes variable scopes of its own, with the global variables of the server's options and
    a suite scope for the session, and sets them as the namespace's: the client's suites and tests do not nest in the
    server's internal suite and test, whose end would reset what Robot Framework knows as the current suite and test.
    Each scope of the client then gets a variable scope of its kind and the events of the listeners of the session's
    libraries, with model objects built from what the client reported.
    """

    def __init__(self, settings: RobotSettings, context: Any) -> None:
        self._context = context
        self._namespace = context.namespace
        self._previous: VariableScopes = self._namespace.variables
        self._variables = VariableScopes(settings)
        # The scope of the session: what a library sets outside the client's scopes lives as long as the session.
        self._variables.start_suite()
        self._namespace.variables = self._variables
        self._open: list[_OpenScope] = []

    def start(self, params: StartScopeParams) -> None:
        if params.kind is ScopeKind.SUITE:
            self._variables.start_suite()
        elif params.kind is ScopeKind.TEST:
            self._variables.start_test()
        else:
            self._variables.start_keyword()
        variables = self._variables.current
        scope = _OpenScope(params.id, params.kind, variables, *self._models(params))
        if params.kind is ScopeKind.SUITE:
            variables["${SUITE_NAME}"] = params.full_name or scope.result.full_name
        elif params.kind is ScopeKind.TEST:
            variables["${TEST_NAME}"] = params.name
        self._open.append(scope)

        output = self._context.output
        if params.kind is ScopeKind.SUITE:
            output.start_suite(scope.data, scope.result)
        elif params.kind is ScopeKind.TEST:
            output.start_test(scope.data, scope.result)
        else:
            output.start_user_keyword(scope.data, scope.implementation, scope.result)

    def end(self, params: EndScopeParams) -> None:
        """End the scope of ``params.id`` and those inside it, innermost first; an unknown id changes nothing."""
        ids = [scope.id for scope in self._open]
        if params.id not in ids:
            return
        index = len(ids) - 1 - ids[::-1].index(params.id)
        while len(self._open) > index:
            # A scope inside the one that ends keeps its own start time.
            start_time = params.start_time if len(self._open) == index + 1 else None
            self._end(self._open[-1], params.status.value, params.message or "", start_time, params.end_time)

    def end_all(self) -> None:
        """End every scope that is still open, innermost first, as failed because the session ended."""
        now = _now().isoformat()
        while self._open:
            self._end(self._open[-1], ScopeStatus.FAIL.value, SESSION_ENDED, None, now)

    def close(self) -> None:
        """End the scopes of the session and put the namespace's own variable scopes back."""
        self.end_all()
        if self._namespace.variables is self._variables:
            session = self._variables.current
            self._variables.end_suite()
            session.clear()
            self._variables.current.clear()
            self._namespace.variables = self._previous

    def _end(self, scope: _OpenScope, status: str, message: str, start_time: str | None, end_time: str | None) -> None:
        outcome = scope.result
        if isinstance(outcome, _ClientSuiteResult):
            outcome.reported_status = status
        else:
            outcome.status = status
        outcome.message = message
        outcome.start_time = _time(start_time) or outcome.start_time
        outcome.end_time = _time(end_time) or _now()

        # As locally, the listeners hear the end while the variables of the scope still exist.
        output = self._context.output
        try:
            if scope.kind is ScopeKind.SUITE:
                output.end_suite(scope.data, outcome)
            elif scope.kind is ScopeKind.TEST:
                output.end_test(scope.data, outcome)
            else:
                output.end_user_keyword(scope.data, scope.implementation, outcome)
        finally:
            self._open.pop()
            if scope.kind is ScopeKind.SUITE:
                self._variables.end_suite()
            elif scope.kind is ScopeKind.TEST:
                self._variables.end_test()
            else:
                self._variables.end_keyword()
            # The values go now, in this thread, and not when the cyclic collector frees the scope in whatever thread.
            scope.variables.clear()

    def _models(self, params: StartScopeParams) -> tuple[Any, Any, Any]:
        """Robot Framework's model objects of a scope, nested in those of the open scopes so that the names match."""
        now = _now()
        parent_suite = next((scope for scope in reversed(self._open) if scope.kind is ScopeKind.SUITE), None)
        if params.kind is ScopeKind.SUITE:
            data = running.TestSuite(
                name=params.name,
                doc=params.doc or "",
                source=params.source,
                parent=parent_suite.data if parent_suite is not None else None,
            )
            outcome = _ClientSuiteResult(
                name=params.name,
                doc=params.doc or "",
                source=params.source,
                start_time=now,
                parent=parent_suite.result if parent_suite is not None else None,
            )
            return data, outcome, None
        if params.kind is ScopeKind.TEST:
            data = running.TestCase(
                name=params.name,
                doc=params.doc or "",
                tags=params.tags or (),
                lineno=params.lineno,
                parent=parent_suite.data if parent_suite is not None else None,
            )
            outcome = result.TestCase(
                name=params.name,
                doc=params.doc or "",
                tags=params.tags or (),
                lineno=params.lineno,
                start_time=now,
                parent=parent_suite.result if parent_suite is not None else None,
            )
            return data, outcome, None
        keyword_type = params.type.value if params.type is not None else "KEYWORD"
        data = _ClientKeywordCall(
            name=params.name,
            args=tuple(params.args or ()),
            assign=tuple(params.assign or ()),
            type=keyword_type,
            lineno=params.lineno,
            reported_source=params.source,
        )
        implementation = running.UserKeyword(name=params.name, doc=params.doc or "", tags=params.tags or ())
        outcome = result.Keyword(
            name=params.name,
            owner=params.owner,
            doc=params.doc or "",
            args=tuple(params.args or ()),
            assign=tuple(VariableAssignment(params.assign or ()).assignment),
            tags=params.tags or (),
            type=keyword_type,
            start_time=now,
        )
        return data, outcome, implementation
