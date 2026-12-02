from flask import Flask

from admin_views import admin_bp
from auth_views import auth_bp
from config import Config
import database
import errors
import security
import views


def create_app(config_object=None, *, user_loader=None):
    """Create and configure the Recipe and Smart Pantry Flask app."""
    app = Flask(__name__)
    app.config.from_object(Config)
    if config_object is not None:
        if isinstance(config_object, dict):
            app.config.from_mapping(config_object)
        else:
            app.config.from_object(config_object)

    database.init_app(app)
    security.init_app(app, user_loader=user_loader)
    errors.register_error_handlers(app)
    app.add_url_rule("/", endpoint="home_page", view_func=views.home_page)
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    return app


if __name__ == "__main__":
    application = create_app()
    application.run(host="0.0.0.0", port=5000, debug=True)
