*** Settings ***
Library    JsonRpcRemote    uri=tcp://127.0.0.1:8271    library_name=Workspace


*** Test Cases ***
The First Test Sets A Project And Opens A Document
    Set Project    Shop
    Open Document    cart.txt
    ${project}=    Project
    Should Be Equal    ${project}    Shop

The Next Test Starts Without Them
    ${project}=    Project
    Should Be Equal    ${project}    none
    ${documents}=    Open Documents
    Should Be Empty    ${documents}
