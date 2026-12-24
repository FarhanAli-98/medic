"""Run the local development server: `python -m ml_suite`."""
import os

from .app import create_app

if __name__ == "__main__":
    app = create_app()
    app.run(host=os.environ.get("APP_HOST", "127.0.0.1"), port=int(os.environ.get("APP_PORT", "8000")), threaded=True)
