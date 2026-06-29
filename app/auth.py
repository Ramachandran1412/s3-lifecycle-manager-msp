from functools import wraps

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash

from app.config import Config
from app.extensions import login_manager
from app.models import MspUser

auth_bp = Blueprint("auth", __name__)

_cached_password = None
_cached_hash = None


def _get_expected_password():
    from flask import has_app_context, current_app

    if has_app_context():
        return current_app.config["MSP_ADMIN_PASSWORD"]
    return Config.MSP_ADMIN_PASSWORD


def _verify_password(password):
    global _cached_password, _cached_hash
    expected = _get_expected_password()
    if expected != _cached_password:
        _cached_password = expected
        _cached_hash = generate_password_hash(expected)
    return check_password_hash(_cached_hash, password)


@login_manager.user_loader
def load_user(user_id):
    if user_id == Config.MSP_ADMIN_USERNAME:
        return MspUser(user_id)
    return None


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        return view(*args, **kwargs)

    return wrapped


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if (
            username == Config.MSP_ADMIN_USERNAME
            and _verify_password(password)
        ):
            login_user(MspUser(username), remember=True)
            next_url = request.args.get("next")
            return redirect(next_url or url_for("dashboard.index"))

        flash("Invalid username or password.", "danger")

    return render_template("auth/login.html")


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))
