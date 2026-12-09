*** Settings ***
Library    JsonRpcRemote    tcp://127.0.0.1:8271    Shop


*** Test Cases ***
A Cart Stays On The Server
    ${cart}=    Open Cart    Ada
    Add Item    ${cart}    apples
    Add Item    ${cart}    pears
    Log    ${cart}
    ${items}=    Items In    ${cart}
    Should Be Equal    ${items}    ${{["apples", "pears"]}}

The Suite Uses The Cart As On The Server
    ${cart}=    Open Cart    Bea
    Should Be Equal    ${cart.owner}    Bea
    IF    $cart    Fail    An empty cart is false.
    Should Be Equal    ${cart.add('apples')}    ${1}
    Should Be Equal    ${{len($cart)}}    ${1}
    FOR    ${item}    IN    @{cart}
        Should Be Equal    ${item}    apples
    END
