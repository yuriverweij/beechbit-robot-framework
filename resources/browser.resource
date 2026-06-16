*** Settings ***
Documentation    Browser library initialisation helpers.
...              Import this resource in every suite that opens a browser.
Library          Browser


*** Variables ***
# These are overridden via robot.toml profiles or --variable on the CLI.
# Do not change defaults here — change them in robot.toml.
${HEADLESS}      False
${BROWSER}       chromium
${TIMEOUT}       10s


*** Keywords ***
Open Browser Session
    [Documentation]    Open a new browser, context, and page.
    ...                Respects ${HEADLESS}, ${BROWSER}, and ${TIMEOUT} variables.
    [Arguments]    ${url}=${EMPTY}
    New Browser    browser=${BROWSER}    headless=${HEADLESS}
    New Context    viewport={'width': 1920, 'height': 1080}
    New Page       ${url}
    Set Browser Timeout    ${TIMEOUT}

Close Browser Session
    [Documentation]    Close all browser contexts and the browser process.
    Close Browser    ALL
