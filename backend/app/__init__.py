from pathlib import Path
import os

from dotenv import load_dotenv
from flask import Flask, session

from .repository import repo
from .routes import bp


def create_app():

    env_path = Path(__file__).resolve().parents[2] / ".env"
    # Load variables from backend/.env
    load_dotenv(dotenv_path=env_path, override=True)

    app = Flask(__name__)

    # Required for sessions
    app.config["SECRET_KEY"] = (
        os.getenv("SECRET_KEY") or "fallback-dev-secret"
    )

    # MySQL configuration
    app.config["MYSQL_HOST"] = os.getenv("MYSQL_HOST", "localhost")
    app.config["MYSQL_PORT"] = int(os.getenv("MYSQL_PORT", "3306"))
    app.config["MYSQL_USER"] = os.getenv("MYSQL_USER", "root")
    app.config["MYSQL_PASSWORD"] = os.getenv("MYSQL_PASSWORD", "")
    app.config["MYSQL_DB"] = os.getenv("MYSQL_DB", "heart_sayings")

    app.config["MYSQL_DATABASE_CHARSET"] = "utf8mb4"
    app.config["MYSQL_CHARSET"] = "utf8mb4"

    # Initialize MySQL extension
    repo.init_app(app)

    # Register routes
    app.register_blueprint(bp)

    # Make admin login state available in all templates
    @app.context_processor
    def inject_admin_status():
        return {
            "admin_logged_in": session.get(
                "admin_logged_in",
                False,
            )
        }

    return app