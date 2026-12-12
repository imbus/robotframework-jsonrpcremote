*** Settings ***
Documentation     A listener of API version 2 hears the end of the test.
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    ScopesV2Lib    rpc_scope=GLOBAL


*** Test Cases ***
Be Heard By A Listener Of API Version 2
    Ping
