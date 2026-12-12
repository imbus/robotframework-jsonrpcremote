*** Settings ***
Documentation     A suite variable lasts for the tests of its suite, and a file opened for the suite is closed
...               when it ends.
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    ScopesLib    rpc_scope=GLOBAL


*** Test Cases ***
Set A Suite Variable
    Set Variable In Scope    value    set in Child    SUITE
    Open For The Suite    ${SUITE_FILE}

Read The Suite Variable In The Same Suite
    ${value}=    Read Variable    value
    Should Be Equal    ${value}    set in Child
