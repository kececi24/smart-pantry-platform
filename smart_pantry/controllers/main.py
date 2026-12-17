from flask import render_template

from smart_pantry.controllers.feed import render_feed_index
from smart_pantry.core.security import current_user


def home_page():
    """Render the cooking feed when signed in, or the public landing page for guests."""
    if current_user() is not None:
        return render_feed_index()
    return render_template("home.html")
