*** Settings ***
Documentation     A session that failed to start is not kept: once the server is reachable
...               again, the next call connects. Uses its own server on port 8274, so the
...               shared server used by the other suites is unaffected.
Library           IsolatedServerControl.py
Suite Setup       Start Server And Use The Library
Suite Teardown    Stop Jsonrpc Server


*** Variables ***
${PORT}           8274


*** Test Cases ***
Next Call Connects Again After A Failed Start
    Stop Jsonrpc Server
    Run Keyword And Expect Error    ConnectionRefusedError: *    Echo    down
    Start Jsonrpc Server    JsonRpcRemote.Echo    port=${PORT}
    ${result}=    Echo    back
    Should Be Equal    ${result}    echo: back


*** Keywords ***
Start Server And Use The Library
    [Documentation]    With rpc_scope=TEST, the session of this call belongs to the suite, so the
    ...                test has to start one of its own.
    Start Jsonrpc Server    JsonRpcRemote.Echo    port=${PORT}
    Import Library    JsonRpcRemote    tcp://127.0.0.1:${PORT}    JsonRpcRemote.Echo    rpc_scope=TEST
    ${result}=    Echo    up
    Should Be Equal    ${result}    echo: up
