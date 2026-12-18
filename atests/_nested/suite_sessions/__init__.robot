*** Settings ***
Documentation     For rpc_scope.robot: remembers a value in the suite setup, in a session with the rpc_scope
...               ${SCOPE}, and finds it in the suite teardown, after the suite below has run.
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    SessionValueLib    rpc_scope=${SCOPE}
Suite Setup       Remember Value    outer
Suite Teardown    The Value Of The Setup Should Be Kept


*** Keywords ***
The Value Of The Setup Should Be Kept
    ${value}=    Recalled Value
    Should Be Equal    ${value}    outer
