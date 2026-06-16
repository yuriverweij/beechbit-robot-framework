*** Settings ***
Documentation     Smoke checks for the live beechbit.dev site. Kept intentionally
...               small — this is the first framework wired into the status page;
...               broaden coverage over time.
Library           RequestsLibrary

*** Variables ***
${BASE_URL}       https://beechbit.dev

*** Test Cases ***
Homepage Responds With 200
    [Documentation]    The site root should return HTTP 200.
    ${resp}=    GET    ${BASE_URL}
    Status Should Be    200    ${resp}

Homepage Contains Brand
    [Documentation]    The homepage HTML should mention the brand name.
    ${resp}=    GET    ${BASE_URL}
    Should Contain    ${resp.text}    beechbit

Status Page Responds With 200
    [Documentation]    The status page itself should be reachable.
    ${resp}=    GET    ${BASE_URL}/status
    Status Should Be    200    ${resp}
