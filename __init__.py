"""Lab pod management for per-team infrastructure assignments.

This plugin allows administrators to create pods, assign them to teams, and
expose pod-specific markdown instructions to competitors.  It also provides
utility helpers used by other pod-aware plugins (for example, the
``pod_specific_challenges`` and ``ping_challenges`` plugins).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Optional

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from sqlalchemy.exc import IntegrityError

from CTFd.models import Teams, db
from CTFd.plugins import (
    bypass_csrf_protection,
    register_admin_plugin_menu_bar,
    register_plugin_assets_directory,
    register_plugin_script,
    register_user_page_menu_bar,
)
from CTFd.plugins.migrations import upgrade
from CTFd.utils import get_config, set_config
from CTFd.utils.config.pages import build_markdown
from CTFd.utils.decorators import admins_only, authed_only
from CTFd.utils.helpers import markup
from CTFd.utils.user import get_current_team, get_current_user

POD_TOKEN_PATTERN = re.compile(r":pod_id:", re.IGNORECASE)


def _ensure_team_accessor() -> None:
    """Attach the ``lab_pod_id`` property to the ``Teams`` model once."""

    if hasattr(Teams, "lab_pod_id"):
        return

    def _get_lab_pod_id(team: Teams) -> Optional[int]:
        pod = getattr(team, "lab_pod", None)
        if pod is None and team.id is not None:
            pod = Pod.query.filter_by(team_id=team.id).first()
            if pod is not None:
                team.lab_pod = pod
        return pod.id if pod is not None else None

    Teams.lab_pod_id = property(_get_lab_pod_id)  # type: ignore[attr-defined]


@dataclass
class PodAssignment:
    """Lightweight representation of a pod for templating purposes."""

    id: int
    team_id: Optional[int]
    team_name: Optional[str]


class Pod(db.Model):
    """Database model representing a pod that may be assigned to a team."""

    __tablename__ = "lab_pods"

    id = db.Column(db.Integer, primary_key=True)
    team_id = db.Column(
        db.Integer,
        db.ForeignKey("teams.id", ondelete="SET NULL"),
        unique=True,
        nullable=True,
    )

    team = db.relationship(
        "Teams",
        backref=db.backref("lab_pod", uselist=False, lazy="joined"),
    )

    def as_assignment(self) -> PodAssignment:
        """Return a serializable representation of the pod."""

        return PodAssignment(
            id=self.id,
            team_id=self.team_id,
            team_name=self.team.name if self.team else None,
        )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<Pod id={self.id} team_id={self.team_id}>"


_ensure_team_accessor()


def get_team_pod_id(team: Optional[Teams] = None) -> Optional[int]:
    """Return the pod identifier associated with ``team``.

    If *team* is ``None`` the currently authenticated user's team is used.
    """

    if team is None:
        team = get_current_team()
    if team is None:
        return None
    if hasattr(team, "lab_pod_id"):
        return team.lab_pod_id  # type: ignore[attr-defined]
    pod = Pod.query.filter_by(team_id=team.id).first()
    return pod.id if pod else None


def substitute_pod_tokens(text: Optional[str], pod_id: Optional[int]) -> str:
    """Replace ``:pod_id:`` tokens inside *text* with *pod_id*.

    Parameters
    ----------
    text:
        The source string which may contain tokens. ``None`` yields an empty
        string.
    pod_id:
        The numeric pod identifier to substitute. If ``None`` the original
        string is returned unchanged.
    """

    if not text:
        return ""
    if pod_id is None:
        return text
    return POD_TOKEN_PATTERN.sub(str(pod_id), text)


admin_blueprint = Blueprint(
    "lab_pods_admin",
    __name__,
    template_folder="templates",
    static_folder="assets",
)
user_blueprint = Blueprint(
    "lab_pods_user",
    __name__,
    template_folder="templates",
    static_folder="assets",
)


def _parse_int(value: Optional[str]) -> Optional[int]:
    """Safely parse an integer from *value* returning ``None`` if invalid."""

    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


@admin_blueprint.route("/admin/lab_pods", methods=["GET", "POST"])
@admins_only
@bypass_csrf_protection
def admin_index():  # type: ignore[override]
    """Render the administration interface and process changes."""

    if request.method == "POST":
        action = request.form.get("action")
        if action == "create":
            return _handle_create_pod()
        if action == "update":
            return _handle_update_pod()
        if action == "update_markdown":
            return _handle_update_markdown()
        abort(400)

    pods = Pod.query.order_by(Pod.id.asc()).all()
    teams = Teams.query.order_by(Teams.name.asc()).all()
    markdown = get_config("lab_pods_markdown") or ""
    return render_template(
        "lab_pods/admin/index.html",
        pods=[pod.as_assignment() for pod in pods],
        teams=teams,
        markdown=markdown,
    )


def _handle_create_pod():
    """Create a new pod from the submitted form data."""

    pod = Pod()
    pod_id = _parse_int(request.form.get("pod_id"))
    team_id = _parse_int(request.form.get("team_id"))

    if pod_id is not None:
        pod.id = pod_id
    pod.team_id = team_id

    db.session.add(pod)
    try:
        db.session.commit()
        flash("Pod created", "success")
    except IntegrityError:
        db.session.rollback()
        flash("Unable to create pod: duplicate id or team assignment", "danger")
    return redirect(url_for("lab_pods_admin.admin_index"))


def _handle_update_pod():
    """Update or delete an existing pod."""

    original_id = _parse_int(request.form.get("original_id"))
    if original_id is None:
        abort(400)

    pod = Pod.query.filter_by(id=original_id).first()
    if pod is None:
        abort(404)

    if request.form.get("delete") == "1":
        db.session.delete(pod)
        db.session.commit()
        flash("Pod deleted", "success")
        return redirect(url_for("lab_pods_admin.admin_index"))

    new_id = _parse_int(request.form.get("pod_id"))
    team_id = _parse_int(request.form.get("team_id"))

    if new_id is not None and new_id != pod.id:
        pod.id = new_id
    pod.team_id = team_id

    try:
        db.session.commit()
        flash("Pod updated", "success")
    except IntegrityError:
        db.session.rollback()
        flash("Unable to update pod: duplicate id or team assignment", "danger")
    return redirect(url_for("lab_pods_admin.admin_index"))


def _handle_update_markdown():
    """Persist the shared lab instructions markdown."""

    content = request.form.get("pod_markdown", "")
    set_config("lab_pods_markdown", content)
    flash("Pod instructions updated", "success")
    return redirect(url_for("lab_pods_admin.admin_index"))


@user_blueprint.route("/lab/pod")
@authed_only
def user_pod_view():
    """Render the competitor-facing pod instructions page."""

    team = get_current_team()
    pod_id = get_team_pod_id(team)
    content = substitute_pod_tokens(get_config("lab_pods_markdown") or "", pod_id)
    html = markup(build_markdown(content)) if content else None

    return render_template(
        "lab_pods/user/view.html",
        user=get_current_user(),
        team=team,
        pod_id=pod_id,
        content=html,
    )


def load(app):
    """Register blueprints and static assets with the host application."""

    upgrade(plugin_name="lab_pods")
    register_plugin_assets_directory(app, base_path="/plugins/CTFd_lab_pods/assets/")
    register_plugin_script("/plugins/CTFd_lab_pods/assets/view.js")
    app.register_blueprint(admin_blueprint)
    app.register_blueprint(user_blueprint)
    register_admin_plugin_menu_bar("Pods", "/admin/lab_pods")
    register_user_page_menu_bar("Pod", "/lab/pod")
