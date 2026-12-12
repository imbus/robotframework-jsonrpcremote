*** Settings ***
Documentation     With rpc_scope=TEST, each test has a session of its own: a global variable ends with it, and
...               the listener hears the real end of the test before the session ends.
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    ScopesLib    rpc_scope=TEST


*** Test Cases ***
Set A Global Variable
    Set Variable In Scope    value    set globally    GLOBAL
    ${value}=    Read Variable    value
    Should Be Equal    ${value}    set globally

Find No Global Variable Of The Session Before
    ${value}=    Read Variable    value
    Should Be Equal    ${value}    ${None}
