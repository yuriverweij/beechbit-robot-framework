*** Settings ***
Documentation    Common keywords and imports shared across all test suites.
Resource         browser.resource


*** Variables ***
${BASE_URL}    https://example.com


*** Keywords ***
Suite Setup Default
    [Documentation]    Standard suite setup: open a browser and navigate to the base URL.
    Open Browser Session    ${BASE_URL}

Suite Teardown Default
    [Documentation]    Standard suite teardown: close all browsers.
    Close Browser Session
