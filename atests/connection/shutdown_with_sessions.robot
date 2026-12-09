*** Settings ***
Documentation     Stopping a server whose sessions run in processes of their own: it ends every session process,
...               closes the client connections and exits with code 0 without the kill fallback. Each test starts
...               a server of its own on port 8295 and stops it at its end, so no test depends on another.
Library           IsolatedServerControl.py
Variables         paths.py
Test Setup        Start Jsonrpc Server    ConnectionLossLib    port=${PORT}    pythonpath=${LIBRARIES}
Test Teardown     Stop Jsonrpc Server
# SIGTERM and the graceful stop are POSIX-only; on Windows, terminate() is a hard kill.
Test Tags         posix


*** Variables ***
${PORT}           8295
${URI}            tcp://127.0.0.1:${PORT}


*** Test Cases ***
Stopping With Two Sessions Closes Both And Exits
    [Documentation]    Each client has a session process of its own; the stop ends both.
    Import Library    JsonRpcRemote    ${URI}    ConnectionLossLib    rpc_scope=TEST    AS    First Client
    Import Library    JsonRpcRemote    ${URI}    ConnectionLossLib    rpc_scope=TEST    AS    Second Client
    ${first}=    First Client.Echo    first
    ${second}=    Second Client.Echo    second
    Should Be Equal    ${first} ${second}    echo: first echo: second
    Stop Jsonrpc Server
    Server Should Have Exited Gracefully
    Run Keyword And Expect Error    ConnectionError: Connection to '${URI}' was lost: *    First Client.Echo    after
    Run Keyword And Expect Error    ConnectionError: Connection to '${URI}' was lost: *    Second Client.Echo    after


*** Keywords ***
Server Should Have Exited Gracefully
    ${code}=    Get Server Exit Code
    Should Be Equal As Integers    ${code}    0
    ${killed}=    Server Was Killed
    Should Be Equal    ${killed}    ${False}
