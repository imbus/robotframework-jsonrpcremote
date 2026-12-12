*** Settings ***
Documentation     Two remote libraries with listeners, each in a session of its own, both hear the end of a test.
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    ScopesLib    rpc_scope=TEST    AS    First Remote
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    ScopesV2Lib    rpc_scope=TEST    AS    Second Remote


*** Test Cases ***
Be Heard By Two Remote Libraries
    First Remote.Names
    Second Remote.Ping
