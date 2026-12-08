*** Settings ***
Documentation     For references.robot: a cart that one test keeps in a suite variable stays on the server for
...               the next test, also after a garbage collection.
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    ReferencesLib    AS    References


*** Test Cases ***
Keep A Cart In A Suite Variable
    ${cart}=    References.Open Cart    kept
    References.Add Item    ${cart}    one
    VAR    ${KEPT CART}    ${cart}    scope=SUITE

Use The Cart In The Next Test
    Evaluate    gc.collect()    modules=gc
    ${live}=    References.Live Carts
    Should Be Equal    ${live}    ${1}
    ${count}=    References.Count Items    ${KEPT CART}
    Should Be Equal    ${count}    ${1}
