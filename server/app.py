"""Kept so the old command still works: python -m server.app starts the one dashboard service.

The dashboard, Settings, Run now and the daily run are one service now (api/serve.py). This file
only forwards to it, so the notes and shortcuts that say server.app start the same thing."""
from api.serve import main

if __name__ == "__main__":
    main()
