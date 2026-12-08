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
