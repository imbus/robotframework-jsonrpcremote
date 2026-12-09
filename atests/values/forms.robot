*** Settings ***
Documentation     Classes with a form of their own: a value of forms_types.Vector travels in the form that its
...               __json_form__ gives, and __from_json_form__ builds it back, on the client as on the server.
...               forms_types is on the module search path of both. The library is imported without pickles, so
...               that only the form can carry a vector. Uses the shared server, except for the test that starts
...               one of its own with --no-pickles on port 8292.
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    FormsLib    rpc_pickles=False    AS    Forms
Library           IsolatedServerControl.py
Variables         paths.py


*** Variables ***
${PORT}                   8271
${NO PICKLES PORT}        8292


*** Test Cases ***
A Declared Return Value Arrives As Its Class
    ${vector}=    Forms.Make Vector    3    4
    Should Be Equal    ${{type($vector).__name__}}    Vector
    Should Be Equal    ${vector.dx}    ${3}
    Should Be Equal    ${vector.dy}    ${4}

A Value Of The Class Goes Back As An Argument
    [Documentation]    Made on the client, so that only its form can carry it to the server.
    ${vector}=    Evaluate    forms_types.Vector(3, 4)    modules=forms_types
    ${length}=    Forms.Length Of    ${vector}
    Should Be Equal    ${length}    ${5.0}

Without Pickles A Value Without A Declared Type Arrives As Its Class
    ${vector}=    Forms.Make Any Vector    3    4
    Should Be Equal    ${{type($vector).__name__}}    Vector
    Should Be Equal    ${vector.dx}    ${3}
    ${length}=    Forms.Length Of    ${vector}
    Should Be Equal    ${length}    ${5.0}

A Server Without Pickles Sends The Form
    Start Jsonrpc Server    FormsLib    port=${NO PICKLES PORT}    pythonpath=${LIBRARIES}    pickles=${False}
    Import Library    JsonRpcRemote    tcp://127.0.0.1:${NO PICKLES PORT}    FormsLib    rpc_scope=TEST
    ...    AS    ServerWithoutPickles
    ${vector}=    ServerWithoutPickles.Make Any Vector    3    4
    Should Be Equal    ${{type($vector).__name__}}    Vector
    Should Be Equal    ${vector.dy}    ${4}
    ${length}=    ServerWithoutPickles.Length Of    ${vector}
    Should Be Equal    ${length}    ${5.0}
    [Teardown]    Stop Jsonrpc Server

A Form That The Class Refuses Fails The Call
    Run Keyword And Expect Error
    ...    ValueError: Return value '{'dx': 'one', 'dy': 2}' (dictionary) cannot be converted to forms_types.Vector: dx and dy must be integers
    ...    Forms.Make Bad Form

A Form That Cannot Be Made Fails The Call With The Message Of The Server
    [Documentation]    An error of the server, not of the keyword: the message names the class and the error, and
    ...                holds no traceback of the server.
    Run Keyword And Expect Error
    ...    The form of a value of 'forms_types.BrokenVector' cannot be made: RuntimeError: the vector is broken
    ...    Forms.Make Broken Vector
