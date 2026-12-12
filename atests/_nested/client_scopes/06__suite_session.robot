*** Settings ***
Documentation     With rpc_scope=SUITE, the listener hears the real end of the suite before the session ends.
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    ScopesLib    rpc_scope=SUITE


*** Test Cases ***
End The Suite Of The Session
    Names
