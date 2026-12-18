*** Settings ***
Documentation     Imports the library with the same arguments as the suite around it, and recalls what it finds
...               of the value of that suite, which is ${EXPECTED}.
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    SessionValueLib    rpc_scope=${SCOPE}


*** Test Cases ***
Recall The Value Of The Outer Suite
    ${value}=    Recalled Value
    Should Be Equal As Strings    ${value}    ${EXPECTED}
