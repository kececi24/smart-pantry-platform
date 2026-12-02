from flask import Flask

from config import Config
import database
import errors
from ingredients_views import ingredients_bp
from pantry_views import pantry_bp
import security
import views


def create_app(
    config_object=None,
    *,
    user_loader=None,
    catalog_service=None,
    pantry_service=None,
):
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

    if catalog_service is not None:
        app.extensions["catalog_service"] = catalog_service
    if pantry_service is not None:
        app.extensions["pantry_service"] = pantry_service

    app.add_url_rule("/", endpoint="home_page", view_func=views.home_page)
    app.register_blueprint(ingredients_bp)
    app.register_blueprint(pantry_bp)
    return app


if __name__ == "__main__":
    application = create_app()
    application.run(host="0.0.0.0", port=5000, debug=True)
