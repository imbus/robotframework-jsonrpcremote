*** Settings ***
Documentation     The suite variable of the sibling suite before has ended, and its file is closed.
Library           OperatingSystem
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    ScopesLib    rpc_scope=GLOBAL


*** Test Cases ***
Find No Suite Variable Of The Sibling
    File Should Not Exist    ${SUITE_FILE}
    ${value}=    Read Variable    value
    Should Be Equal    ${value}    ${None}
