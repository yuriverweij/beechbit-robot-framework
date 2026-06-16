*** Settings ***
Documentation    Example test suite.
...              Replace this with your own tests.
...              See https://robotframework.org/robotframework/ for syntax reference.
Resource         common.resource

Suite Setup      Suite Setup Default
Suite Teardown   Suite Teardown Default


*** Test Cases ***
Page Title Is Correct
    [Documentation]    Verify the landing page has the expected title.
    [Tags]    smoke    example
    Get Title  ==  beechbit.dev — Yuri · field lab

Main Heading Is Visible
    [Documentation]    Verify the main heading is present on the page.
    [Tags]    smoke    example
    Get Element    h1
