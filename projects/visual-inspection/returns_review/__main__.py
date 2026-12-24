"""Run the local development server: `python -m returns_review`."""
from .app import create_app
from .config import Settings

settings = Settings.from_environment()
create_app(settings).run(host=settings.host, port=settings.port, debug=False)
