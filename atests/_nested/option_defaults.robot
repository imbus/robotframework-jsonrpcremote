*** Settings ***
Documentation     For option_defaults.robot, which sets ROBOT_JSONRPC_SCOPE to TEST: the import without options has
...               a session for each test, and the import with rpc_scope=SUITE one for the suite.
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    SessionValueLib    AS    FromEnvironment
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    SessionValueLib    rpc_scope=SUITE    AS    FromImport
Suite Setup       Remember A Value With Both Imports


*** Test Cases ***
Only The Import With rpc_scope=SUITE Finds The Value Of The Suite Setup
    ${value}=    FromEnvironment.Recalled Value
    Should Be Equal    ${value}    ${None}
    ${value}=    FromImport.Recalled Value
    Should Be Equal    ${value}    suite setup


*** Keywords ***
Remember A Value With Both Imports
    FromEnvironment.Remember Value    suite setup
    FromImport.Remember Value    suite setup
