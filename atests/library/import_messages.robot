*** Settings ***
Documentation     Warnings and errors of a remote library's import reach the client as execution errors, as those of
...               a local library do, and the server creates the instance of a library as often as a local import
...               does. The suite setup runs _nested/import_messages.robot once, as a client of its own, against a
...               server of this suite on port 8298.
Library           Collections
Library           IsolatedServerControl.py
Library           NestedRobot.py
Variables         paths.py
Suite Setup       Run The Client That Imports The Libraries
Suite Teardown    Stop Jsonrpc Server


*** Variables ***
${PORT}           8298
${URI}            tcp://127.0.0.1:${PORT}


*** Test Cases ***
A Warning At The Import Of A Remote Library Is An Execution Error
    Should Contain X Times    ${ERRORS}    ImportWarningLib: no configuration found    1
    Should Contain X Times    ${ERRORS}    ImportWarningLib: warning at the import of the module    1
    Should Not Contain Match    ${ERRORS}    *info in the constructor*

An Error About A Keyword That Robot Framework Cannot Create Is An Execution Error
    Should Contain Match    ${ERRORS}    Error in library 'BrokenKeywordLib': Adding keyword 'add_items' failed: *

A Remote Library With The Scope TEST Is Created Twice At Its Import
    Import Library    JsonRpcRemote    ${URI}    CountingTestLib    rpc_scope=TEST    AS    Counting
    ${instances}=    Counting.Instances
    Should Be Equal As Integers    ${instances}    2


*** Keywords ***
Run The Client That Imports The Libraries
    Start Jsonrpc Server    ImportWarningLib BrokenKeywordLib CountingTestLib    port=${PORT}
    ...    pythonpath=${LIBRARIES}
    ${output}=    Run Nested Suite    ${NESTED}${/}import_messages.robot    ${OUTPUT_DIR}${/}import-messages
    ...    PORT:${PORT}
    ${errors}=    Get Execution Errors    ${output}
    VAR    ${ERRORS}    ${errors}    scope=SUITE
