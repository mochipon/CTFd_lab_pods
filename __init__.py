"""Lab pod management for per-team infrastructure assignments.

This plugin allows administrators to create pods, assign them to teams, and
expose pod-specific markdown instructions to competitors.  It also provides
utility helpers used by other pod-aware plugins (for example, the
``pod_specific_challenges`` and ``ping_challenges`` plugins).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from CTFd.models import Teams, db
from CTFd.plugins import (
    bypass_csrf_protection,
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

# Configure logger for the plugin
logger = logging.getLogger(__name__)

POD_TOKEN_PATTERN = re.compile(r":pod_id:", re.IGNORECASE)


def _ensure_team_accessor() -> None:
    """Attach the ``lab_pod_id`` property to the ``Teams`` model once.

    This function dynamically adds a property to the Teams model to access
    the associated lab pod ID. This is done only once to avoid redundant
    property attachments.
    """
    if hasattr(Teams, "lab_pod_id"):
        return

    def _get_lab_pod_id(team: Teams) -> int | None:
        """Get the lab pod ID associated with a team.

        Args:
            team: The team instance to get the pod ID for.

        Returns:
            The pod ID if found, None otherwise.

        """
        try:
            pod = getattr(team, "lab_pod", None)
            if pod is None and team.id is not None:
                pod = Pod.query.filter_by(team_id=team.id).first()
                if pod is not None:
                    team.lab_pod = pod
        except SQLAlchemyError:
            logger.exception("Error retrieving pod for team %s", team.id)
            return None
        else:
            return pod.id if pod is not None else None

    Teams.lab_pod_id = property(_get_lab_pod_id)  # type: ignore[attr-defined]


@dataclass
class PodAssignment:
    """Lightweight representation of a pod for templating purposes."""

    id: int
    team_id: int | None
    team_name: str | None


class Pod(db.Model):
    """Database model representing a pod that may be assigned to a team.

    A pod represents a lab environment that can be assigned to a team.
    Each pod has a unique ID and can be associated with at most one team.

    Attributes:
        id: Unique identifier for the pod.
        team_id: Foreign key to the associated team, if any.
        team: Relationship to the associated team.

    """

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
        """Return a serializable representation of the pod.

        Returns:
            PodAssignment: A dataclass containing pod information for templates.

        Raises:
            SQLAlchemyError: If database access fails.

        """
        try:
            return PodAssignment(
                id=self.id,
                team_id=self.team_id,
                team_name=self.team.name if self.team else None,
            )
        except Exception:
            logger.exception("Error creating pod assignment for pod %s", self.id)
            raise

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        """Return a developer-friendly string representation of the pod."""
        return f"<Pod id={self.id} team_id={self.team_id}>"


_ensure_team_accessor()


def get_team_pod_id(team: Teams | None = None) -> int | None:
    """Return the pod identifier associated with the specified team.

    This function retrieves the pod ID for a given team. If no team is
    specified, it uses the currently authenticated user's team.

    Args:
        team: The team to get the pod ID for. If None, uses current user's team.

    Returns:
        The pod ID if found, None otherwise.

    Raises:
        SQLAlchemyError: If database query fails.

    """
    try:
        if team is None:
            team = get_current_team()
        if team is None:
            return None

        # Use cached property if available
        if hasattr(team, "lab_pod_id"):
            return team.lab_pod_id  # type: ignore[attr-defined]

        # Fallback to direct query
        pod = Pod.query.filter_by(team_id=team.id).first()
    except SQLAlchemyError:
        logger.exception(
            "Error retrieving pod ID for team %s",
            team.id if team else "None",
        )
        return None
    except (AttributeError, TypeError):
        logger.exception("Unexpected error in get_team_pod_id")
        return None
    else:
        return pod.id if pod else None


def substitute_pod_tokens(text: str, pod_id: int) -> str:
    """Replace ``:pod_id:`` tokens inside text with the specified pod ID.

    This function performs token substitution in markdown or HTML content,
    replacing all instances of `:pod_id:` with the actual pod identifier.

    Args:
        text: The text containing tokens to substitute. Can be None.
        pod_id: The pod ID to substitute. If None, no substitution occurs.

    Returns:
        The text with tokens substituted, or empty string if text is None.

    Examples:
        >>> substitute_pod_tokens("Connect to pod :pod_id:", 42)
        "Connect to pod 42"
        >>> substitute_pod_tokens(None, 42)
        ""
        >>> substitute_pod_tokens("No tokens here", None)
        "No tokens here"

    """
    if not text:
        return ""
    if pod_id is None:
        return text

    try:
        return POD_TOKEN_PATTERN.sub(str(pod_id), text)
    except (TypeError, ValueError):
        logger.exception("Error substituting pod tokens")
        return text  # Return original text on error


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


def _parse_int(value: str | None) -> int | None:
    """Safely parse an integer from a string value.

    This utility function converts string representations of integers
    to actual integers, handling edge cases gracefully.

    Args:
        value: String representation of an integer, or None.

    Returns:
        Parsed integer if valid, None otherwise.

    Examples:
        >>> _parse_int("42")
        42
        >>> _parse_int("")
        None
        >>> _parse_int("not_a_number")
        None

    """
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        logger.debug("Failed to parse integer from '%s'", value)
        return None


@admin_blueprint.route("/admin/lab_pods", methods=["GET", "POST"])
@admins_only
@bypass_csrf_protection
def admin_index() -> str:  # type: ignore[override]
    """Render the administration interface and process changes.

    Handles both GET requests to display the admin interface and POST
    requests to process form submissions for pod management.

    Returns:
        Rendered HTML template for the admin interface or redirect response.

    Raises:
        HTTPException: For invalid actions or missing parameters.

    """
    if request.method == "POST":
        action = request.form.get("action")
        if action == "create":
            return _handle_create_pod()
        if action == "update":
            return _handle_update_pod()
        if action == "update_markdown":
            return _handle_update_markdown()
        abort(400)

    try:
        pods = Pod.query.order_by(Pod.id.asc()).all()
        teams = Teams.query.order_by(Teams.name.asc()).all()
        markdown = get_config("lab_pods_markdown") or ""
        return render_template(
            "lab_pods/admin/index.html",
            pods=[pod.as_assignment() for pod in pods],
            teams=teams,
            markdown=markdown,
        )
    except SQLAlchemyError:
        logger.exception("Error loading admin interface")
        flash("Error loading pod data", "danger")
        return render_template(
            "lab_pods/admin/index.html",
            pods=[],
            teams=[],
            markdown="",
        )


def _handle_create_pod() -> str:
    """Create a new pod from the submitted form data.

    Processes form data to create a new pod with optional ID and team assignment.
    Handles database integrity constraints gracefully.

    Returns:
        Redirect response to the admin index page.

    """
    try:
        pod = Pod()
        pod_id = _parse_int(request.form.get("pod_id"))
        team_id = _parse_int(request.form.get("team_id"))

        if pod_id is not None:
            pod.id = pod_id
        pod.team_id = team_id

        db.session.add(pod)
        db.session.commit()
        flash("Pod created", "success")
        logger.info("Pod created successfully: %s", pod.id)

    except IntegrityError:
        db.session.rollback()
        logger.warning("Failed to create pod due to integrity constraint")
        flash("Unable to create pod: duplicate id or team assignment", "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception("Database error creating pod")
        flash("Database error occurred while creating pod", "danger")

    return redirect(url_for("lab_pods_admin.admin_index"))


def _handle_update_pod() -> str:
    """Update or delete an existing pod.

    Processes form data to either update pod properties or delete the pod entirely.
    Handles database integrity constraints and missing resources gracefully.

    Returns:
        Redirect response to the admin index page.

    Raises:
        HTTPException: If required parameters are missing or pod not found.

    """
    original_id = _parse_int(request.form.get("original_id"))
    if original_id is None:
        abort(400)

    try:
        pod = Pod.query.filter_by(id=original_id).first()
        if pod is None:
            abort(404)

        if request.form.get("delete") == "1":
            db.session.delete(pod)
            db.session.commit()
            flash("Pod deleted", "success")
            logger.info("Pod deleted: %s", original_id)
            return redirect(url_for("lab_pods_admin.admin_index"))

        new_id = _parse_int(request.form.get("pod_id"))
        team_id = _parse_int(request.form.get("team_id"))

        if new_id is not None and new_id != pod.id:
            pod.id = new_id
        pod.team_id = team_id

        db.session.commit()
        flash("Pod updated", "success")
        logger.info("Pod updated: %s", pod.id)

    except IntegrityError:
        db.session.rollback()
        logger.warning(
            "Failed to update pod %s due to integrity constraint",
            original_id,
        )
        flash("Unable to update pod: duplicate id or team assignment", "danger")
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception("Database error updating pod %s", original_id)
        flash("Database error occurred while updating pod", "danger")

    return redirect(url_for("lab_pods_admin.admin_index"))


def _handle_update_markdown() -> str:
    """Persist the shared lab instructions markdown.

    Updates the global pod markdown content stored in CTFd configuration.
    This content will be displayed to users with pod token substitution.

    Returns:
        Redirect response to the admin index page.

    """
    try:
        content = request.form.get("pod_markdown", "")
        set_config("lab_pods_markdown", content)
        flash("Pod instructions updated", "success")
        logger.info("Pod instructions updated, length: %d characters", len(content))
    except Exception:
        logger.exception("Error updating pod instructions")
        flash("Error occurred while updating pod instructions", "danger")

    return redirect(url_for("lab_pods_admin.admin_index"))


@user_blueprint.route("/lab/pod")
@authed_only
def user_pod_view() -> str:
    """Render the competitor-facing pod instructions page.

    Displays pod-specific instructions to authenticated users, with token
    substitution for their assigned pod ID.

    Returns:
        Rendered HTML template with pod information and instructions.

    """
    try:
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
    except Exception:
        logger.exception("Error rendering user pod view")
        # Return a safe fallback page on error
        return render_template(
            "lab_pods/user/view.html",
            user=get_current_user(),
            team=None,
            pod_id=None,
            content=None,
        )


def load(app: object) -> None:
    """Register blueprints and static assets with the host application.

    This function is called by CTFd to initialize the plugin. It performs
    database migrations, registers static assets and routes, and sets up
    menu items.

    Args:
        app: The Flask application instance.

    """
    try:
        upgrade(plugin_name="lab_pods")
        register_plugin_assets_directory(
            app,
            base_path="/plugins/CTFd_lab_pods/assets/",
        )
        register_plugin_script("/plugins/CTFd_lab_pods/assets/view.js")
        app.register_blueprint(admin_blueprint)
        app.register_blueprint(user_blueprint)
        register_user_page_menu_bar("Pod Information", "/lab/pod")
        logger.info("Lab Pods plugin loaded successfully")
    except Exception:
        logger.exception("Error loading Lab Pods plugin")
        raise
