*** Settings ***
Documentation     Tests whose ends the listener of the remote library hears; some fail on purpose.
Library           OperatingSystem
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    ScopesLib    rpc_scope=GLOBAL


*** Test Cases ***
Fail On Purpose
    Fail    boom

Open A File For The Test
    Open For The Test    ${TEST_FILE}

Find The File Of The Test Before Closed
    File Should Not Exist    ${TEST_FILE}

Have A Teardown
    No Operation
    [Teardown]    Clean Up

Fail In The Teardown
    No Operation
    [Teardown]    Fail    teardown failed

Be Skipped
    Skip    not today

Have A Failing Listener
    Fail In The Listener At The End Of The Test


*** Keywords ***
Clean Up
    No Operation
