*** Settings ***
Documentation     Objects that stay on the server: a keyword that returns one gives the suite a remote object,
...               which travels back to the keywords of its session as the object itself, and the server keeps
...               the object as long as the suite can reach a remote object for it. Its attributes, methods and
...               operations are those of the object on the server. ReferencesLib keeps only weak references to
...               its carts, so Live Carts tells whether the server still keeps them. Uses the shared server,
...               except for the tests that start one of their own, on ports 8290, 8291 and 8293.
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
${NO OBJECT ACCESS PORT}  8293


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

Extended Variable Syntax Reads Attributes
    ${cart}=    References.Open Cart    apple
    Should Be Equal    ${cart.name}    apple

An Attribute Read Gives The Current Value
    ${cart}=    References.Open Cart    old
    Should Be Equal    ${cart.name}    old
    References.Change Cart Name    ${cart}    new
    Should Be Equal    ${cart.name}    new

A Method Returns A Value And Changes The Object
    ${cart}=    References.Open Cart
    Should Be Equal    ${cart.add_item('apple')}    ${1}
    ${count}=    References.Count Items    ${cart}
    Should Be Equal    ${count}    ${1}

A Method Takes A Remote Object
    ${cart}=    References.Open Cart    first
    ${other}=    References.Open Cart    second
    References.Add Item    ${other}    pear
    ${count}=    Evaluate    $cart.merge($other)
    Should Be Equal    ${count}    ${1}
    ${left}=    References.Count Items    ${other}
    Should Be Equal    ${left}    ${0}

A Remote Object Compares With A Value As On The Server
    ${label}=    References.Open Label    OK
    Should Be Equal    ${label}    OK
    Should Not Be Equal    ${label}    NO

IF Uses The Truth Value Of The Server
    ${cart}=    References.Open Cart
    IF    ${cart}    Fail    An empty cart is false.
    References.Add Item    ${cart}    one
    IF    not $cart    Fail    A cart with an item is true.

A FOR Loop Over A Remote Iterable
    ${cart}=    References.Open Cart
    References.Add Item    ${cart}    apple
    References.Add Item    ${cart}    pear
    VAR    @{items}
    FOR    ${item}    IN    @{cart}
        Append To List    ${items}    ${item}
    END
    Should Be Equal    ${items}    ${{["apple", "pear"]}}

A Remote Iterator Produces One Item Per Request
    ${numbers}=    References.Numbers    10
    ${first}=    Evaluate    next($numbers)
    ${second}=    Evaluate    next($numbers)
    Should Be Equal    ${{[$first, $second]}}    ${{[1, 2]}}
    ${produced}=    References.Produced Items
    Should Be Equal    ${produced}    ${{[1, 2]}}

hasattr Of A Missing Name Is False
    ${cart}=    References.Open Cart
    Should Not Be True    hasattr($cart, 'missing')
    Should Be True    hasattr($cart, 'name')

A Private Name Fails Without A Request
    ${cart}=    References.Open Cart
    Run Keyword And Expect Error
    ...    *AttributeError: A remote object of 'references_types.Cart' has no attribute '_check' here: names that start with '_' stay on the server.
    ...    Log    ${cart._check('item')}

An Exception Of A Method Names Its Type
    ${cart}=    References.Open Cart
    Run Keyword And Expect Error    *ValueError: bad item    Log    ${cart.add_item('bad item')}

Object Access Is Refused With --no-object-access
    Start Jsonrpc Server    ReferencesLib    port=${NO OBJECT ACCESS PORT}    pythonpath=${LIBRARIES}
    ...    object_access=${False}
    Import Library    JsonRpcRemote    tcp://127.0.0.1:${NO OBJECT ACCESS PORT}    ReferencesLib    rpc_scope=TEST
    ...    AS    WithoutObjectAccess
    ${cart}=    WithoutObjectAccess.Open Cart    apple
    ${other}=    WithoutObjectAccess.Open Cart    pear
    VAR    ${turned off}    Object access is turned off: the server was started with --no-object-access
    Run Keyword And Expect Error
    ...    *: Cannot read the attribute 'name' of <Cart apple with 0 items>: ${turned off} (robot/get_attribute).
    ...    Log    ${cart.name}
    Run Keyword And Expect Error
    ...    Cannot get the truth value of <Cart apple with 0 items>: ${turned off} (robot/operation).
    ...    Log If True    ${cart}
    Run Keyword And Expect Error
    ...    Cannot compare <Cart apple with 0 items> with ==: ${turned off} (robot/operation).
    ...    Should Be Equal    ${cart}    ${other}
    WithoutObjectAccess.Add Item    ${cart}    one
    ${count}=    WithoutObjectAccess.Count Items    ${cart}
    Should Be Equal    ${count}    ${1}
    [Teardown]    Stop Jsonrpc Server

A Sequence Without __iter__ Is Used By Index
    ${shelf}=    References.Open Shelf
    Should Be True    'pear' in $shelf
    ${items}=    Evaluate    list($shelf)
    Should Be Equal    ${items}    ${{["apple", "pear"]}}
    Run Keyword And Expect Error    *has no item in index 9.    Log    ${shelf}[9]
    Should Not Be True    hasattr($shelf, 'missing')

A Remote Sequence Is Sliced Without Pickles
    Import Library    JsonRpcRemote    tcp://127.0.0.1:${PORT}    ReferencesLib    rpc_pickles=False
    ...    rpc_scope=TEST    AS    SlicingWithoutPickles
    ${cart}=    SlicingWithoutPickles.Open Cart
    SlicingWithoutPickles.Add Item    ${cart}    apple
    SlicingWithoutPickles.Add Item    ${cart}    pear
    Should Be Equal    ${cart}[1:]    ${{["pear"]}}

A Computed Attribute Is Read As A Value
    ${cart}=    References.Open Cart
    References.Add Item    ${cart}    apple
    Should Be Equal    ${cart.size}    ${1}

A Remote Object Is Not Equal To A Value That Cannot Travel
    ${cart}=    References.Open Cart
    Should Not Be Equal    ${cart}    ${{lambda: 0}}

A Method Of A Remote Object Does Not Travel
    ${cart}=    References.Open Cart
    Run Keyword And Expect Error
    ...    TypeError: The method 'add_item' of a remote object of 'references_types.Cart' does not travel: call it, or pass the remote object.
    ...    References.Take Anything    ${cart.add_item}

A Callable Remote Object Takes Named Arguments
    ${greeter}=    References.Open Greeter
    ${greeting}=    Evaluate    $greeter('Ada', greeting='Hi')
    Should Be Equal    ${greeting}    Hi, Ada

The Traceback Of The Server Is In The Log Of An AttributeError
    ${cart}=    References.Open Cart
    ${level}=    Set Log Level    DEBUG
    Run Keyword And Expect Error    *AttributeError: 'int' object has no attribute 'items'
    ...    Call Method    ${cart}    merge    ${1}
    Set Log Level    ${level}
    ${messages}=    Get Captured Log Messages
    Should Be True    any("[remote] Traceback" in message for message in $messages)

A Return Value That Fails To Decode Releases Its Objects
    Start Jsonrpc Server    ServerOnlyLib    port=${SERVER ONLY PORT}    pythonpath=${SERVER_ONLY}
    Import Library    JsonRpcRemote    tcp://127.0.0.1:${SERVER ONLY PORT}    ServerOnlyLib    rpc_scope=TEST
    ...    AS    ServerOnlyValues
    Run Keyword And Expect Error    *No module named 'ServerOnlyTypes'*
    ...    ServerOnlyValues.Open Cart With A Server Only Value
    ${live}=    ServerOnlyValues.Live Server Only Carts
    Should Be Equal    ${live}    ${0}
    [Teardown]    Stop Jsonrpc Server

A Result That A Timeout Gives Up Releases Its Objects
    ${output}=    Run Nested Suite    ${NESTED}${/}references${/}timeout.robot
    ...    ${OUTPUT_DIR}${/}nested-references-timeout    PORT:${PORT}    allow_failures=${True}
    ${results}=    Get Test Results    ${output}
    # Robot Framework 7.2 puts the evaluated expression in front of the timeout.
    Should Match    ${results}[Give Up A Method Call]    FAIL: *Test timeout 300 milliseconds exceeded.
    Should Start With    ${results}[The Late Result Releases Its Object]    PASS

A Remote Object Of The Suite Setup Fails In A Test With rpc_scope=TEST
    Run Nested Suite    ${NESTED}${/}references${/}suite_setup_object.robot
    ...    ${OUTPUT_DIR}${/}nested-references-suite-setup-object    PORT:${PORT}

A Remote Object Of Another Import Fails
    Import Library    JsonRpcRemote    tcp://127.0.0.1:${PORT}    ReferencesLib    rpc_scope=TEST
    ...    AS    OtherReferences
    ${cart}=    References.Open Cart
    Run Keyword And Expect Error
    ...    TypeError: Argument 'cart' holds a remote object of 'references_types.Cart' that belongs to a session of another suite, test or import of JsonRpcRemote.
    ...    OtherReferences.Count Items    ${cart}


*** Keywords ***
Log If True
    [Arguments]    ${value}
    IF    ${value}    Log    true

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
