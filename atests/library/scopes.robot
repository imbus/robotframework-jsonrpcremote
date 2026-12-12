*** Settings ***
Documentation     The server follows the scopes of the client: variables that a remote library sets end with the
...               client's test, user keyword, suite or session, and the listeners of remote libraries hear the start
...               and end of the client's suites, tests and user keywords. The suite setup runs the suites of
...               _nested/client_scopes once, as a client of its own, against a server of this suite on port 8296;
...               the tests check their results and what the listeners of ScopesLib and ScopesV2Lib wrote. The tests
...               that run here import ScopesLib with rpc_scope=TEST, each in a session of its own.
Library           Collections
Library           OperatingSystem
Library           IsolatedServerControl.py
Library           NestedRobot.py
Variables         paths.py
Suite Setup       Run The Suites Of The Client
Suite Teardown    Stop Jsonrpc Server


*** Variables ***
${PORT}           8296
${URI}            tcp://127.0.0.1:${PORT}
# Named after ScopesLib.EVENTS_FILE.
${EVENTS_FILE}    ${TEMPDIR}${/}jsonrpcremote-scopes-events.txt
${SUITE_FILE}     ${TEMPDIR}${/}jsonrpcremote-scopes-opened-for-the-suite.txt
${TEST_FILE}      ${TEMPDIR}${/}jsonrpcremote-scopes-opened-for-the-test.txt


*** Test Cases ***
A Test Variable Of The Server Ends With The Test
    Nested Tests Should Pass    Set A Test Variable    Find No Test Variable Of The Test Before

A Local Variable Of The Server Ends With The User Keyword
    Import Library    JsonRpcRemote    ${URI}    ScopesLib    rpc_scope=TEST    AS    Remote
    Set A Local Variable On The Server
    ${value}=    Remote.Read Variable    value
    Should Be Equal    ${value}    ${None}

A Suite Variable Of The Server Ends With The Suite
    Nested Tests Should Pass    Read The Suite Variable In The Same Suite    Find No Suite Variable Of The Sibling

The Server Knows The Names Of The Test And The Suite
    Import Library    JsonRpcRemote    ${URI}    ScopesLib    rpc_scope=TEST    AS    Remote
    ${names}=    Remote.Names
    Should Be Equal    ${names}    ${{[$SUITE_NAME, $TEST_NAME]}}

Objects In An Ended Test Variable Are Gone When The Test Ends
    Nested Tests Should Pass    Keep An Object In A Test Variable    Find The Object Of The Test Before Gone

A Global Variable Of The Server Ends With The Session
    Nested Tests Should Pass    Set A Global Variable    Find No Global Variable Of The Session Before

The Listener Of A Remote Library Hears The End Of A Failed Test
    Should Be Equal    ${RESULTS}[Fail On Purpose]    FAIL: boom
    List Should Contain Value    ${EVENTS}    end_test Fail On Purpose FAIL boom

The Listener Of A Remote Library Hears A User Keyword With Its Arguments
    Import Library    JsonRpcRemote    ${URI}    ScopesLib    rpc_scope=TEST    AS    Remote
    # Starts the session of this test, if the library of an earlier test started none.
    Remote.Names
    Log In    admin
    ${events}=    Get File    ${EVENTS_FILE}
    Should Contain    ${events}    start_user_keyword Log In ['admin'] KEYWORD\nend_user_keyword Log In PASS\n

The Listener Cleans Up Before The Next Test Starts
    Nested Tests Should Pass    Open A File For The Test    Find The File Of The Test Before Closed

A Listener Of API Version 2 Hears The End Of A Test
    VAR    ${test}    Be Heard By A Listener Of API Version 2
    List Should Contain Value    ${EVENTS}    v2 end_test ${test} PASS Client Scopes.Version 2.${test}

The Listener Hears The Start And End Of Nested Suites
    ${suites}=    Evaluate
    ...    [event for event in $EVENTS if event.partition(" ")[2].startswith("Client Scopes.Suites")]
    VAR    @{expected}
    ...    start_suite Client Scopes.Suites
    ...    start_suite Client Scopes.Suites.Child
    ...    end_suite Client Scopes.Suites.Child PASS
    ...    start_suite Client Scopes.Suites.Sibling
    ...    end_suite Client Scopes.Suites.Sibling PASS
    ...    end_suite Client Scopes.Suites PASS
    Lists Should Be Equal    ${suites}    ${expected}

The Listener Cleans Up Before The Next Suite Starts
    Nested Tests Should Pass    Set A Suite Variable    Find No Suite Variable Of The Sibling

The End Of A Test Comes After Its Teardown
    ${start}=    Get Index From List    ${EVENTS}    start_user_keyword Clean Up [] TEARDOWN
    Should Be Equal    ${EVENTS}[${start + 1}]    end_user_keyword Clean Up PASS
    Should Be Equal    ${EVENTS}[${start + 2}]    end_test Have A Teardown PASS

A Test That Fails In Its Teardown Ends With FAIL
    List Should Contain Value    ${EVENTS}    end_test Fail In The Teardown FAIL Teardown failed: | teardown failed

The Listener Hears A Skipped Test As SKIP
    List Should Contain Value    ${EVENTS}    end_test Be Skipped SKIP not today

A Failing Listener Of A Remote Library Shows As An Execution Error
    Should Be Equal    ${RESULTS}[Have A Failing Listener]    PASS:${SPACE}
    List Should Contain Value    ${ERRORS}    Calling method 'end_test' of listener 'Listener' failed: cleanup failed

The Listener Hears The Real End Of A Test With rpc_scope=TEST
    List Should Contain Value    ${EVENTS}    end_test Set A Global Variable PASS

The Listener Hears The Real End Of A Suite With rpc_scope=SUITE
    List Should Contain Value    ${EVENTS}    end_suite Client Scopes.Suite Session PASS

Two Remote Libraries With Listeners Both Hear The End Of A Test
    List Should Contain Value    ${EVENTS}    end_test Be Heard By Two Remote Libraries PASS
    VAR    ${test}    Be Heard By Two Remote Libraries
    List Should Contain Value    ${EVENTS}    v2 end_test ${test} PASS Client Scopes.Two Libraries.${test}


*** Keywords ***
Run The Suites Of The Client
    Remove Files    ${EVENTS_FILE}    ${SUITE_FILE}    ${TEST_FILE}
    Start Jsonrpc Server    ScopesLib ScopesV2Lib    port=${PORT}    pythonpath=${LIBRARIES}
    ${output}=    Run Nested Suite    ${NESTED}${/}client_scopes    ${OUTPUT_DIR}${/}client-scopes
    ...    PORT:${PORT}    SUITE_FILE:${SUITE_FILE}    TEST_FILE:${TEST_FILE}    allow_failures=${True}
    ${results}=    Get Test Results    ${output}
    ${errors}=    Get Execution Errors    ${output}
    ${events}=    Get File    ${EVENTS_FILE}
    VAR    ${RESULTS}    ${results}    scope=SUITE
    VAR    ${ERRORS}    ${errors}    scope=SUITE
    VAR    ${EVENTS}    ${events.splitlines()}    scope=SUITE

Nested Tests Should Pass
    [Arguments]    @{tests}
    FOR    ${test}    IN    @{tests}
        Should Be Equal    ${RESULTS}[${test}]    PASS:${SPACE}    ${test}: ${RESULTS}[${test}]    values=False
    END

Set A Local Variable On The Server
    Remote.Set Variable In Scope    value    local    LOCAL
    ${value}=    Remote.Read Variable    value
    Should Be Equal    ${value}    local

Log In
    [Arguments]    ${user}
    Log    ${user}
