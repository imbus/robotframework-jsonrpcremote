*** Settings ***
Documentation     Imports remote libraries that warn at their import and that have a keyword that Robot Framework
...               cannot create; the suite that runs this one checks the execution errors.
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    ImportWarningLib    AS    Warning
Library           JsonRpcRemote    tcp://127.0.0.1:${PORT}    BrokenKeywordLib    AS    Broken


*** Test Cases ***
Use The Remote Libraries
    Warning.Ping
    Broken.Ping
