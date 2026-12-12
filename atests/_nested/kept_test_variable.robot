*** Settings ***
Documentation     A test variable of the server lasts past its test where the server does not follow the client's
...               scopes: with rpc_client_scopes=${CLIENT_SCOPES} for the library and the server given by the suite
...               that runs this one.
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    ScopesLib    rpc_scope=GLOBAL
...               rpc_client_scopes=${CLIENT_SCOPES}


*** Test Cases ***
Set A Test Variable
    Set Variable In Scope    value    set in the first test    TEST

Find The Test Variable Of The Test Before
    ${value}=    Read Variable    value
    Should Be Equal    ${value}    set in the first test
