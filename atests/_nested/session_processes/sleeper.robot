*** Settings ***
Documentation     A client of its own for session_processes.robot: calls a keyword on the server on port ${PORT}
...               that writes the file ${MARKER} and then sleeps, so that another client can call while it sleeps.
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    SessionProcessLib


*** Test Cases ***
Sleep While Another Client Calls
    ${result}=    Sleep And Return    8    ${MARKER}
    Should Be Equal    ${result}    slept
