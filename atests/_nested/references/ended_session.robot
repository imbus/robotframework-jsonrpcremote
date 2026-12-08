*** Settings ***
Documentation     For references.robot: with rpc_scope=TEST, a remote object that a suite variable keeps
...               belongs to a session that has ended in the next test.
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    ReferencesLib    rpc_scope=TEST    AS    References


*** Test Cases ***
Keep A Cart In A Suite Variable
    ${cart}=    References.Open Cart
    VAR    ${OLD CART}    ${cart}    scope=SUITE

Pass The Cart Of The Ended Session
    Run Keyword And Expect Error
    ...    TypeError: Argument 'cart' holds a remote object of 'references_types.Cart' that belongs to a session that has ended.
    ...    References.Count Items    ${OLD CART}
