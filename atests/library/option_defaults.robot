*** Settings ***
Documentation     The environment sets the defaults of the client options: an import that does not give an option
...               takes the value of its variable, an option of the import goes first, and an invalid value fails the
...               import with the name of the variable. Uses its own server on port 8299, so the shared server used
...               by the other suites is unaffected.
Library           OperatingSystem
Library           IsolatedServerControl.py
Library           NestedRobot.py
Variables         paths.py
Suite Setup       Start Jsonrpc Server    SessionValueLib    port=${PORT}    pythonpath=${LIBRARIES}
Suite Teardown    Stop Jsonrpc Server


*** Variables ***
${PORT}           8299


*** Test Cases ***
The Environment Sets The Scope Of Imports That Give None
    [Documentation]    The nested run inherits the environment of this test.
    Set Environment Variable    ROBOT_JSONRPC_SCOPE    TEST
    Run Nested Suite    ${NESTED}${/}option_defaults.robot    ${OUTPUT_DIR}${/}nested-option-defaults    PORT:${PORT}
    [Teardown]    Remove Environment Variable    ROBOT_JSONRPC_SCOPE

An Invalid Value In The Environment Fails The Import With The Name Of The Variable
    Set Environment Variable    ROBOT_JSONRPC_TIMEOUT    soon
    Run Keyword And Expect Error    *Invalid value for ROBOT_JSONRPC_TIMEOUT: Invalid time string 'soon'.*
    ...    Import Library    JsonRpcRemote    tcp://127.0.0.1:${PORT}    SessionValueLib
    [Teardown]    Remove Environment Variable    ROBOT_JSONRPC_TIMEOUT
