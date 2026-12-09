*** Settings ***
Documentation     For references.robot: a timeout of Robot Framework gives up a method call of a remote object, whose
...               result comes later with an object in it. The client releases the object when the result arrives.
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    ReferencesLib    AS    References


*** Test Cases ***
Give Up A Method Call
    [Timeout]    0.3s
    ${before}=    References.Thread Bound Alive
    VAR    ${ALIVE BEFORE}    ${before}    scope=SUITE
    ${factory}=    References.Open Factory
    Evaluate    $factory.make_later(1)

The Late Result Releases Its Object
    # Until the late result has arrived, and with it the release of the object in it.
    Sleep    1.5s
    ${after}=    References.Thread Bound Alive
    Should Be Equal    ${after}    ${ALIVE BEFORE}
