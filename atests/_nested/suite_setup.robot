*** Settings ***
Documentation     For rpc_scope.robot: with rpc_scope=TEST, the suite setup and teardown share a session, and the
...               test has one of its own, without the value that the suite setup remembered.
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    SessionValueLib    rpc_scope=TEST
Suite Setup       Remember Value    setup
Suite Teardown    The Value Of The Setup Should Be Kept


*** Test Cases ***
Find No Value Of The Suite Setup
    ${value}=    Recalled Value
    Should Be Equal    ${value}    ${None}


*** Keywords ***
The Value Of The Setup Should Be Kept
    ${value}=    Recalled Value
    Should Be Equal    ${value}    setup
