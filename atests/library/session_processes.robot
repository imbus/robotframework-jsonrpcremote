*** Settings ***
Documentation     By default the server runs the session of each client connection in a process of its own: clients
...               do not wait for each other, a library with the scope GLOBAL has an instance per session, the
...               listener of such a library is closed with its session, and the warning after a reconnect says that
...               the server-side state was reset. Each test starts a server of its own on port 8294 and removes the
...               files of the libraries first, so no test depends on another. Sessions one after the other run as
...               nested runs, each a client of its own whose session ends with its run.
Library           Collections
Library           OperatingSystem
Library           IsolatedServerControl.py
Library           LogCapture.py
Library           NestedRobot.py
Variables         paths.py
Test Setup        Start A Server Of Its Own
Test Teardown     Stop Jsonrpc Server


*** Variables ***
${PORT}           8294
${URI}            tcp://127.0.0.1:${PORT}
${COUNTERS}       ${NESTED}${/}counters.robot
${SLEEPER}        ${NESTED}${/}session_processes${/}sleeper.robot
# Named after GlobalCounterLib.EVENTS_FILE. Not ${events}: Robot Framework ignores the case of variable names.
${EVENTS_FILE}    ${TEMPDIR}${/}jsonrpcremote-global-counter-events.txt
${MARKER}         ${TEMPDIR}${/}jsonrpcremote-session-process-sleeping.txt
${RESET}          Connection to '${URI}' was lost: *. Reconnected after *; the remote library was imported
...               again, so its server-side state was reset.


*** Test Cases ***
Each Session Has Its Own Global Library
    Run Nested Suite    ${COUNTERS}    ${OUTPUT_DIR}${/}session-processes-first-session    PORT:${PORT}    GLOBAL:1
    Run Nested Suite    ${COUNTERS}    ${OUTPUT_DIR}${/}session-processes-second-session    PORT:${PORT}    GLOBAL:1

The Listener Of A Global Library Is Closed With Its Session
    Run Nested Suite    ${COUNTERS}    ${OUTPUT_DIR}${/}session-processes-closing    PORT:${PORT}    GLOBAL:1
    Wait Until Keyword Succeeds    10s    0.2s    Events Should Contain Close Once

Two Clients Do Not Wait For Each Other
    Start Nested Suite In The Background    ${SLEEPER}    ${OUTPUT_DIR}${/}session-processes-sleeper
    ...    PORT:${PORT}    MARKER:${MARKER}
    Wait Until Created    ${MARKER}    timeout=60s
    # The other client sleeps for 8 seconds. Neither the import, which starts a session, nor the call waits for it.
    ${started}=    Evaluate    time.monotonic()
    Import Library    JsonRpcRemote    ${URI}    SessionProcessLib    rpc_scope=TEST    AS    Answering Client
    ${answer}=    Answering Client.Answer
    ${took}=    Evaluate    time.monotonic() - $started
    Should Be Equal    ${answer}    answered
    Should Be True    $took < 4    The import and the call took ${took} seconds.
    Nested Suite In The Background Should Be Running
    Wait For The Nested Suite In The Background
    [Teardown]    Run Keywords    Stop The Nested Suite In The Background    AND    Stop Jsonrpc Server

A Reconnect To A Global Library Over TCP Says Its State Was Reset
    Import Library    JsonRpcRemote    ${URI}    GlobalCounterLib    rpc_scope=TEST
    ...    rpc_connect_retry_timeout=30s    rpc_connect_retry_interval=0.2s    AS    Reconnecting Client
    ${count}=    Reconnecting Client.Count    before
    Should Be Equal As Integers    ${count}    1
    Stop Jsonrpc Server
    Start A Server Of Its Own
    ${count}=    Reconnecting Client.Count    after
    Should Be Equal As Integers    ${count}    1
    ${logs}=    Get Captured Log Messages
    Should Contain Match    ${logs}    ${RESET}


*** Keywords ***
Start A Server Of Its Own
    Remove File    ${EVENTS_FILE}
    Remove File    ${MARKER}
    Start Jsonrpc Server    GlobalCounterLib SuiteCounterLib TestCounterLib SessionProcessLib
    ...    port=${PORT}    pythonpath=${LIBRARIES}

Events Should Contain Close Once
    ${content}=    Get File    ${EVENTS_FILE}
    Should Contain X Times    ${content.splitlines()}    close    1
