from flask import Flask

import views


def create_app():
    """Create and configure the Recipe and Smart Pantry Flask app."""
    app = Flask(__name__)
    app.add_url_rule("/", endpoint="home_page", view_func=views.home_page)
    return app


if __name__ == "__main__":
    application = create_app()
    application.run(host="0.0.0.0", port=5000, debug=True)
