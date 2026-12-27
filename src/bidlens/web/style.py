"""How the page looks. Colours and the font are set in .streamlit/config.toml."""

STYLE = """
<style>
  .block-container { max-width: 1320px; padding: 0 1.5rem 3rem; }
  /* Streamlit's own bar floats over ours, so only its buttons take clicks. */
  [data-testid="stHeader"] { background: transparent; pointer-events: none; }
  [data-testid="stHeader"] button, [data-testid="stHeader"] a { pointer-events: auto; }
  .stButton button, .stDownloadButton button, .stFormSubmitButton button,
  .stLinkButton a, [data-testid="stFileUploader"] section button { min-height: 44px; }
  .stForm .stRadio [role="radiogroup"] label { min-height: 44px; align-items: center; }
  .stTabs [role="tab"],
  [data-testid="stButtonGroup"] button { min-height: 44px; }
  [data-testid="stProgress"] [role="progressbar"] > div {
    background-color: #DDE4EA; }

  /* The bar at the top */
  .st-key-topbar, .st-key-topbar_demo { background: #FFF; min-height: 3.75rem;
    position: relative; box-shadow: 0 0 0 100vmax #FFF;
    clip-path: inset(0 -100vmax); column-gap: 1.75rem; row-gap: 0; }
  .st-key-topbar::after, .st-key-topbar_demo::after { content: ""; position: absolute;
    left: -100vmax; right: -100vmax; bottom: 0; height: 1px; background: #D5DCE3; }
  .st-key-topbar_demo { padding-right: 8rem; }  /* Fork and GitHub sit here */
  .bl-brand { font-size: 1.25rem; font-weight: 700; margin: 0; line-height: 1.4; }
  .bl-brand span { background: #FFE98A; padding: 0 .12em .05em; margin-left: .04em; }
  .st-key-topbar button, .st-key-topbar_demo button { min-height: 3.75rem;
    border-radius: 0; border-bottom: 3px solid transparent; padding: 3px .25rem 0;
    color: #465361; }
  .st-key-nav_on button { color: #0B4F6C; border-bottom-color: #0B4F6C; }
  .st-key-nav_on button p { font-weight: 600; }

  /* Text */
  :where([data-testid="stHtml"]) h1 { margin: 0; padding: 0; line-height: 1.2;
    overflow-wrap: anywhere; }
  :where([data-testid="stHtml"]) p { margin: 0; }
  .bl-lead { font-size: 1.125rem; line-height: 1.55; color: #34414F;
    max-width: 58ch; margin: 0; }
  .bl-muted { color: #465361; margin: 0; }
  .bl-name { font-weight: 600; margin: 0; overflow-wrap: anywhere; }
  .bl-line { margin: .25rem 0; overflow-wrap: anywhere; }
  .bl-do { margin: .5rem 0 0; font-weight: 500; color: #0B4F6C; }
  dl.bl-evidence.bl-evidence { border-left: 3px solid #E9C62C; padding: 0 0 0 .875rem;
    margin: .5rem 0 0; }
  .bl-evidence dt { font-size: .9375rem; color: #465361; margin: 0; }
  .bl-evidence dd { margin: .125rem 0; overflow-wrap: anywhere; }
  .bl-evidence dd + dt { margin-top: .75rem; }
  dl.bl-facts.bl-facts { margin: 0; padding: 0; }
  .bl-facts dt { font-size: .9375rem; color: #465361; }
  .bl-facts dd { margin: 0 0 .75rem; font-weight: 500; overflow-wrap: anywhere; }
  .bl-facts dd:last-child { margin-bottom: 0; }
  [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p,
  [data-testid="stWidgetLabel"] p { color: #465361; opacity: 1; }

  /* White panels on the grey page */
  [class*="st-key-panel_"], [class*="st-key-finding_"] { background: #FFF; }
  [class*="st-key-finding_"][class*="_on"] { border-color: #0B4F6C;
    box-shadow: inset 3px 0 0 #0B4F6C; }

  /* The list of bidders */
  .st-key-panel_table { padding: 0; gap: 0; overflow: hidden; }
  .bl-head { display: grid; grid-template-columns: 3fr 5fr 2.3fr 1.7fr; gap: 1rem;
    margin: 0; padding: .625rem 1.25rem; font-size: .9375rem; color: #465361;
    border-bottom: 1px solid #D5DCE3; }
  [class*="st-key-row_"] { position: relative; padding: .75rem 1.25rem; }
  [class*="st-key-row_"]:not(.st-key-row_1) { border-top: 1px solid #E4E9EE; }
  [class*="st-key-row_"]:hover { background: #F3F7F9; }
  [class*="st-key-row_"] button { color: #0B4F6C; }
  /* The whole row opens the bidder */
  [class*="st-key-row_"] button::after { content: ""; position: absolute; inset: 0; }
  [class*="st-key-row_"] [data-testid="stColumn"] * { position: static; }
  [class*="st-key-row_"]:focus-within { outline: 2px solid #0B4F6C;
    outline-offset: -2px; }

  /* The document beside the findings */
  [data-testid="stColumn"]:has(.st-key-panel_viewer) { position: sticky; top: 1rem;
    align-self: flex-start; }
  .st-key-viewer_page.st-key-viewer_page { height: auto; flex: none;
    max-height: max(22rem, 100vh - 12rem); overflow: auto;
    background: #E3E8ED; border: 1px solid #D5DCE3; padding: .75rem; }
  .st-key-viewer_page > * { flex: none; }
  .st-key-viewer_page img { box-shadow: 0 1px 4px rgb(23 33 43 / .22); }
  :has(> .st-key-viewer_back) { display: none; }
  .bl-crop { display: block; width: 100%; border: 1px solid #D5DCE3; }

  .st-key-footer { border-top: 1px solid #D5DCE3; margin-top: 2rem;
    padding-top: 1rem; }

  @media (max-width: 640px) {
    .block-container { padding: 0 1rem 5rem; }
    .st-key-topbar, .st-key-topbar_demo { column-gap: 1rem; padding-top: .75rem; }
    /* Fork and GitHub float over the first line, so the views go on the second. */
    .st-key-topbar_demo > :has(> .st-key-brand) { flex: 1 0 100%; width: 100%; }
    .st-key-topbar button, .st-key-topbar_demo button { min-height: 2.75rem; }
    .st-key-topbar_demo { padding-right: 0; }
    .st-key-topbar_marks { display: none; }
    .bl-head { display: none; }
    [class*="st-key-row_"] [data-testid="stHorizontalBlock"] { gap: .5rem; }
    [data-testid="stColumn"]:has(.st-key-panel_viewer) { position: static; }
    .st-key-viewer_page.st-key-viewer_page { max-height: 70vh; }
    :has(> .st-key-viewer_back) { display: flex; }
  }
</style>
"""
