from flask import render_template


def home_page():
    """Render the public opening screen."""
    return render_template("home.html")
