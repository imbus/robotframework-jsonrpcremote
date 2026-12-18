*** Settings ***
Documentation     rpc_scope given as a string from Python, as by a library built on the client, ends the
...               session with each test, and an unknown rpc_scope fails the import and names the valid
...               scopes. A session belongs to the suite or test in which it began, also when suites lie in
...               another suite or a suite setup calls remote keywords. The client library is imported in
...               the suite setup, once the server runs. Uses its own server on port 8279, so the shared
...               server used by the other suites is unaffected.
Library           IsolatedServerControl.py
Library           NestedRobot.py
Variables         paths.py
Suite Setup       Start The Server And Remember A Value
Suite Teardown    Stop Jsonrpc Server


*** Variables ***
${PORT}           8279
${URI}            tcp://127.0.0.1:${PORT}


*** Test Cases ***
A Value Is Kept Within A Test
    TestScopedRemote.Remember Value    first test
    ${value}=    TestScopedRemote.Recalled Value
    Should Be Equal    ${value}    first test

A Test Runs In A Session Of Its Own
    [Documentation]    The test sees a fresh library instance, without the value of the suite setup.
    ${value}=    TestScopedRemote.Recalled Value
    Should Be Equal    ${value}    ${None}

An Unknown rpc_scope Fails The Import And Names The Valid Scopes
    [Documentation]    The client converts rpc_scope the way Robot Framework does, with its error.
    Run Keyword And Expect Error    *Available: 'GLOBAL', 'SUITE' and 'TEST'*
    ...    Import Library    JsonRpcRemote    ${URI}    SessionValueLib    rpc_scope=weekly

A GLOBAL Session Keeps Its State Across Suites
    Run Nested Suite    ${NESTED}${/}scopes    ${OUTPUT_DIR}${/}nested-scope-global
    ...    PORT:${PORT}    SCOPE:GLOBAL    EXPECTED:kept

A SUITE Session Ends With Its Suite
    Run Nested Suite    ${NESTED}${/}scopes    ${OUTPUT_DIR}${/}nested-scope-suite
    ...    PORT:${PORT}    SCOPE:SUITE    EXPECTED:None

A Suite Below Another One Does Not See The State Of The Outer Suite
    Run Nested Suite    ${NESTED}${/}suite_sessions    ${OUTPUT_DIR}${/}nested-suite-sessions-suite
    ...    PORT:${PORT}    SCOPE:SUITE    EXPECTED:None

A GLOBAL Session Lasts From The Outer Suite To The Suites Below
    Run Nested Suite    ${NESTED}${/}suite_sessions    ${OUTPUT_DIR}${/}nested-suite-sessions-global
    ...    PORT:${PORT}    SCOPE:GLOBAL    EXPECTED:outer

The State Of A Suite Setup Does Not Reach The Tests With rpc_scope=TEST
    Run Nested Suite    ${NESTED}${/}suite_setup.robot    ${OUTPUT_DIR}${/}nested-suite-setup    PORT:${PORT}


*** Keywords ***
Start The Server And Remember A Value
    [Documentation]    Imports the library that passes rpc_scope="TEST" as a string. The session that keeps the
    ...                value belongs to the suite.
    Start Jsonrpc Server    SessionValueLib    port=${PORT}    pythonpath=${LIBRARIES}
    Import Library    ${LIBRARIES}${/}TestScopedRemote.py    ${URI}
    TestScopedRemote.Remember Value    suite setup
