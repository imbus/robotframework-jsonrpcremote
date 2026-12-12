*** Settings ***
Documentation     A test variable and the objects in it end with the test on the server.
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    ScopesLib    rpc_scope=GLOBAL


*** Test Cases ***
Set A Test Variable
    Set Variable In Scope    value    set in this test    TEST
    ${value}=    Read Variable    value
    Should Be Equal    ${value}    set in this test

Find No Test Variable Of The Test Before
    ${value}=    Read Variable    value
    Should Be Equal    ${value}    ${None}

Keep An Object In A Test Variable
    Turn Off Garbage Collector
    Keep Object In Test Variable
    ${alive}=    Live Objects
    Should Be Equal As Integers    ${alive}    1

Find The Object Of The Test Before Gone
    ${alive}=    Live Objects
    Should Be Equal As Integers    ${alive}    0
