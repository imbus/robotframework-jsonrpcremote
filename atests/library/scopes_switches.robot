*** Settings ***
Documentation     Where the server does not follow the client's scopes, a test variable of the server lasts past its
...               test, as without the reports: with rpc_client_scopes=False for the library, with a server started
...               with --no-client-scopes, and with a server that runs all sessions in one execution. Each test
...               starts a server of its own on port 8297 and runs _nested/kept_test_variable.robot against it.
Library           IsolatedServerControl.py
Library           NestedRobot.py
Variables         paths.py
Test Teardown     Stop Jsonrpc Server


*** Variables ***
${PORT}           8297


*** Test Cases ***
A Library Imported With rpc_client_scopes=False Keeps Its Test Variable
    Start Jsonrpc Server    ScopesLib    port=${PORT}    pythonpath=${LIBRARIES}
    Run Nested Suite    ${NESTED}${/}kept_test_variable.robot    ${OUTPUT_DIR}${/}scopes-off-for-the-library
    ...    PORT:${PORT}    CLIENT_SCOPES:False

A Server Started With --no-client-scopes Keeps The Test Variable
    Start Jsonrpc Server    ScopesLib    port=${PORT}    pythonpath=${LIBRARIES}    client_scopes=${False}
    Run Nested Suite    ${NESTED}${/}kept_test_variable.robot    ${OUTPUT_DIR}${/}scopes-off-on-the-server
    ...    PORT:${PORT}    CLIENT_SCOPES:True

A Server With One Execution For All Sessions Keeps The Test Variable
    Start Jsonrpc Server    ScopesLib    port=${PORT}    pythonpath=${LIBRARIES}    session_processes=${False}
    Run Nested Suite    ${NESTED}${/}kept_test_variable.robot    ${OUTPUT_DIR}${/}scopes-with-one-execution
    ...    PORT:${PORT}    CLIENT_SCOPES:True
