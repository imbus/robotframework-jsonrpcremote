*** Settings ***
Documentation     Objects that stay on the server: a keyword that returns one gives the suite a remote object,
...               which travels back to the keywords of its session as the object itself, and the server keeps
...               the object as long as the suite can reach a remote object for it. ReferencesLib keeps only
...               weak references to its carts, so Live Carts tells whether the server still keeps them. Uses
...               the shared server, except for the tests that start one of their own, on ports 8290 and 8291.
...               Sequences over several tests run in nested suites, each within one test here.
Library           Collections
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    ReferencesLib    AS    References
Library           GarbageLib.py
Library           IsolatedServerControl.py
Library           LogCapture.py
Library           NestedRobot.py
Variables         paths.py


*** Variables ***
${PORT}                   8271
${SERVER ONLY PORT}       8290
${NO PICKLES PORT}        8291


*** Test Cases ***
A Returned Object Comes Back As The Same Object
    ${cart}=    References.Open Cart    apple
    Should Be Equal    ${{type($cart).__name__}}    RemoteObject
    References.Add Item    ${cart}    one
    References.Add Item    ${cart}    two
    ${count}=    References.Count Items    ${cart}
    Should Be Equal    ${count}    ${2}
    References.Same Cart    ${cart}

A Remote Object Shows The Repr Of The Server In The Log
    ${cart}=    References.Open Cart    shown in the log
    Log    ${cart}
    ${messages}=    Get Captured Log Messages
    Should Contain    ${messages}    <Cart shown in the log with 0 items>

The Same Object Gives Equal Remote Objects
    ${cart}=    References.Open Cart
    ${again}=    References.Return Cart    ${cart}
    Should Be Equal    ${again}    ${cart}

Different Objects Are Not Equal
    ${first}=    References.Open Cart
    ${second}=    References.Open Cart
    Should Not Be Equal    ${first}    ${second}

A Copied Dictionary Holds The Same Remote Object
    ${cart}=    References.Open Cart
    VAR    &{holder}    cart=${cart}
    ${copy}=    Copy Dictionary    ${holder}    deepcopy=True
    Should Be True    $copy["cart"] is $cart

Reading An Attribute Fails With A Clear Message
    ${cart}=    References.Open Cart
    Run Keyword And Expect Error
    ...    *A remote object of 'references_types.Cart' has no attribute 'items' here: the object stays on the server, where only the keywords of its library use it.
    ...    Log    ${cart.items}

A List Of Remote Objects Goes Through A FOR Loop
    ${carts}=    References.Open Carts    3
    FOR    ${cart}    IN    @{carts}
        References.Add Item    ${cart}    one
    END
    FOR    ${cart}    IN    @{carts}
        ${count}=    References.Count Items    ${cart}
        Should Be Equal    ${count}    ${1}
    END

Two Returned Objects Unpack Into Two Variables
    ${first}    ${second}=    References.Open Two Carts
    Should Be Equal As Strings    ${first}    <Cart first with 0 items>
    Should Be Equal As Strings    ${second}    <Cart second with 0 items>
    References.Same Cart    ${first}
    References.Same Cart    ${second}

An Object Without Weak References Travels And Comes Back
    ${cart}=    References.Open Slotted Cart
    ${count}=    References.Count Slotted Items    ${cart}
    Should Be Equal    ${count}    ${2}

A Cart In A Local Variable Is Released After Its Keyword
    Collect Garbage
    ${before}=    References.Live Carts
    Open A Cart In A Local Variable
    Collect Garbage
    ${after}=    References.Live Carts
    Should Be Equal    ${after}    ${before}

A Cart That Is Not Assigned Is Released
    Collect Garbage
    ${before}=    References.Live Carts
    References.Open Cart
    Collect Garbage
    ${after}=    References.Live Carts
    Should Be Equal    ${after}    ${before}

A Cart Returned By A User Keyword Stays
    Collect Garbage
    ${before}=    References.Live Carts
    ${cart}=    Open A Cart And Return It
    Collect Garbage
    ${after}=    References.Live Carts
    Should Be Equal    ${after}    ${before + 1}
    References.Add Item    ${cart}    one

A Cart In A Suite Variable Stays For The Next Test
    Run Nested Suite    ${NESTED}${/}references${/}suite_variable.robot
    ...    ${OUTPUT_DIR}${/}nested-references-suite-variable    PORT:${PORT}

A Thread-Bound Object Stays Usable
    Collect Garbage
    ${before}=    References.Thread Bound Alive
    Use A Thread-Bound Object
    Collect Garbage
    ${after}=    References.Thread Bound Alive
    Should Be Equal    ${after}    ${before}
    ${violations}=    References.Thread Violations
    Should Be Empty    ${violations}

A Declared Class That Is Not Installed On The Client Is No Failure
    Start Jsonrpc Server    ServerOnlyLib    port=${SERVER ONLY PORT}    pythonpath=${SERVER_ONLY}
    Import Library    JsonRpcRemote    tcp://127.0.0.1:${SERVER ONLY PORT}    ServerOnlyLib    rpc_scope=TEST
    ...    AS    ServerOnlyReferences
    ${cart}=    ServerOnlyReferences.Open Server Only Cart
    Should Be Equal    ${{type($cart).__name__}}    RemoteObject
    Should Be Equal As Strings    ${cart}    <ServerOnlyCart>
    ${described}=    ServerOnlyReferences.Describe Server Only Cart    ${cart}
    Should Be Equal    ${described}    a cart
    [Teardown]    Stop Jsonrpc Server

An Argument That Also Takes A Text Gets The Object
    ${cart}=    References.Open Cart    fig
    ${described}=    References.Describe    ${cart}
    Should Be Equal    ${described}    the cart fig
    ${described}=    References.Describe    fig
    Should Be Equal    ${described}    the text fig

A Library Converter Gets The Original Object
    ${cart}=    References.Open Cart    plum
    ${name}=    References.Cart Name From Ref    ${cart}
    Should Be Equal    ${name}    plum (the cart itself)

References Travel Without Pickles
    Import Library    JsonRpcRemote    tcp://127.0.0.1:${PORT}    ReferencesLib    rpc_pickles=False
    ...    rpc_scope=TEST    AS    ClientWithoutPickles
    Remote Objects Make A Round Trip    ClientWithoutPickles

References Travel From A Server Without Pickles
    Start Jsonrpc Server    ReferencesLib    port=${NO PICKLES PORT}    pythonpath=${LIBRARIES}    pickles=${False}
    Import Library    JsonRpcRemote    tcp://127.0.0.1:${NO PICKLES PORT}    ReferencesLib    rpc_scope=TEST
    ...    AS    ServerWithoutPickles
    Remote Objects Make A Round Trip    ServerWithoutPickles
    [Teardown]    Stop Jsonrpc Server

A Remote Object Of An Ended Session Fails
    Run Nested Suite    ${NESTED}${/}references${/}ended_session.robot
    ...    ${OUTPUT_DIR}${/}nested-references-ended-session    PORT:${PORT}

A Remote Object Of Another Import Fails
    Import Library    JsonRpcRemote    tcp://127.0.0.1:${PORT}    ReferencesLib    rpc_scope=TEST
    ...    AS    OtherReferences
    ${cart}=    References.Open Cart
    Run Keyword And Expect Error
    ...    TypeError: Argument 'cart' holds a remote object of 'references_types.Cart' that belongs to another import of JsonRpcRemote.
    ...    OtherReferences.Count Items    ${cart}


*** Keywords ***
Open A Cart In A Local Variable
    ${cart}=    References.Open Cart    local
    References.Add Item    ${cart}    one

Open A Cart And Return It
    ${cart}=    References.Open Cart    returned
    RETURN    ${cart}

Use A Thread-Bound Object
    ${bound}=    References.Open Thread Bound
    ${used}=    References.Use Thread Bound    ${bound}
    Should Be Equal    ${used}    used

Remote Objects Make A Round Trip
    [Arguments]    ${alias}
    ${first}    ${second}=    Run Keyword    ${alias}.Open Two Carts
    Should Be Equal    ${{type($first).__name__}}    RemoteObject
    Run Keyword    ${alias}.Add Item    ${second}    one
    ${count}=    Run Keyword    ${alias}.Count Items    ${second}
    Should Be Equal    ${count}    ${1}
    ${count}=    Run Keyword    ${alias}.Count Items    ${first}
    Should Be Equal    ${count}    ${0}
    ${carts}=    Run Keyword    ${alias}.Open Carts    2
    ${count}=    Run Keyword    ${alias}.Count Items    ${carts}[1]
    Should Be Equal    ${count}    ${0}
