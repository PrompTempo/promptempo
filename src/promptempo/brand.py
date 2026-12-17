"""Product name, palette and logo. Renaming the product starts here."""

NAME = "promptempo"         # package, CLI and data-directory name
DISPLAY = "Promptempo"      # wordmark
TAGLINE = "Usage, cost and habits across every AI coding tool"
CLOUD = "https://promptempo.com"       # the public site, for signing in when no other address is given

# Categorical palette (validated light/dark pairs from the dataviz reference palette).
SERIES_LIGHT = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
SERIES_DARK = ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#0ca30c", "#9085e9", "#e66767"]

# The mark: a gauge with its needle, inside a rounded square.
LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" role="img" aria-label="Promptempo">
<rect width="64" height="64" rx="14" fill="#0e1116"/>
<path d="M14 44 A18 18 0 0 1 50 44" fill="none" stroke="#3987e5" stroke-width="5" stroke-linecap="round"/>
<path d="M14 44 A18 18 0 0 1 26 27" fill="none" stroke="#1baf7a" stroke-width="5" stroke-linecap="round"/>
<line x1="32" y1="44" x2="43" y2="30" stroke="#f2f3f5" stroke-width="4" stroke-linecap="round"/>
<circle cx="32" cy="44" r="4.5" fill="#f2f3f5"/>
</svg>"""
