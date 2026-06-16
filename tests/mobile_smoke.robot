*** Settings ***
Documentation     Mobile smoke checks for the live beechbit.dev site. Verifies the
...               markup that makes the site usable on a phone — the responsive
...               viewport and the hamburger menu that exposes the nav once the
...               desktop nav collapses at the ≤820px breakpoint. HTTP-level only
...               (no browser), matching smoke.robot, so it runs in the same CI.
Library           RequestsLibrary

*** Variables ***
${BASE_URL}       https://beechbit.dev

*** Test Cases ***
Homepage Declares A Responsive Viewport
    [Documentation]    Without a device-width viewport the page renders zoomed-out
    ...                and unreadable on phones.
    ${resp}=    GET    ${BASE_URL}
    Should Contain    ${resp.text}    width=device-width

Homepage Exposes The Mobile Menu Toggle
    [Documentation]    The hamburger button is the only way to reach the nav once
    ...                it collapses on mobile, so its markup must ship.
    ${resp}=    GET    ${BASE_URL}
    Should Contain    ${resp.text}    lab-menu-btn
    Should Contain    ${resp.text}    aria-controls="lab-nav"

Homepage Mobile Menu Lists The Nav Links
    [Documentation]    The collapsed menu is useless if it has no links — confirm
    ...                each destination is present in the markup.
    ${resp}=    GET    ${BASE_URL}
    Should Contain    ${resp.text}    Work
    Should Contain    ${resp.text}    Making
    Should Contain    ${resp.text}    Status
    Should Contain    ${resp.text}    Contact

Status Page Shares The Mobile Menu Toggle
    [Documentation]    The nav chrome is shared across layouts, so the hamburger
    ...                must be reachable on /status too.
    ${resp}=    GET    ${BASE_URL}/status
    Should Contain    ${resp.text}    lab-menu-btn
    Should Contain    ${resp.text}    aria-controls="lab-nav"
