"""PhD Tracker: deep-work timer, paper log and weekly goals for Windows.

Module map:
    config     per-PC settings (config.json next to the launcher)
    stats      pure aggregation / formatting helpers
    storage    CSV + goals.json reading/writing, CSV import/merge
    dashboard  HTML dashboard builder (assets/ holds its CSS and JS)
    server     localhost HTTP server for the editable dashboard
    app        tray icon, hotkey, Tk popups (the only module importing GUI libraries)
"""
