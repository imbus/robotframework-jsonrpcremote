*** Settings ***
Documentation     For references.robot: with rpc_scope=TEST, a remote object of the suite setup belongs to the
...               session of the suite, which stays open while the tests run in sessions of their own.
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    ReferencesLib    rpc_scope=TEST    AS    References
Suite Setup       Keep A Cart In A Suite Variable


*** Test Cases ***
Pass The Cart Of The Suite Setup
    Run Keyword And Expect Error
    ...    TypeError: Argument 'cart' holds a remote object of 'references_types.Cart' that belongs to a session of another suite, test or import of JsonRpcRemote.
    ...    References.Count Items    ${SUITE CART}

Read The Name Of The Cart Of The Suite Setup
    Should Be Equal    ${SUITE CART.name}    apple


*** Keywords ***
Keep A Cart In A Suite Variable
    ${cart}=    References.Open Cart    apple
    VAR    ${SUITE CART}    ${cart}    scope=SUITE
