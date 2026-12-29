"""
Walker authentication bridge.

The Jaclang engine runs every walker inside a guest context and never sees the
JSON Web Token that the browser sends. The API edge therefore forwards the
authenticated identity as reserved fields on the walker payload, and this
module lifts those fields into the request context that the walkers read
through `request_context.get_user_id()`.

Without this bridge every walker that guards itself with the request context
answers "Authentication required" even for a correctly signed in user, and
walkers that do not guard themselves expose their data to anonymous callers.

The patch is installed when the Jaclang module is loaded, which happens before
the first walker is spawned.

Author: Cavin Otieno
"""

import secrets
import threading

import request_context

try:
    from jaclang.runtimelib import server as _jac_server
except Exception:  # pragma: no cover - the runtime is optional outside the engine
    _jac_server = None

# Reserved payload fields that carry the authenticated identity.
IDENTITY_FIELDS = (
    "_jac_user_id",
    "_jac_user_string_id",
    "_jac_username",
    "_jac_email",
    "_jac_admin_role",
    "_jac_is_admin",
)

_install_lock = threading.Lock()
_original_spawn_walker = None
_original_validate_token = None


def _resolve_engine_username(token):
    """
    Map an application token to an engine user name.

    The engine keeps its own users in a session file and its own token store.
    An application user is represented by an engine user named
    "app_<user_id>" so that the walker runs against that user's own root node
    instead of the shared guest root.

    Returns the engine user name, or None when the token is not valid.
    """
    from user_auth import auth_manager

    token_data = auth_manager.validate_jwt_token(token)
    if not token_data.get("valid"):
        return None

    user_id = token_data.get("user_id")
    if not user_id:
        return None

    return "app_" + str(user_id), token_data


def _install():
    """Install the engine patches exactly once."""
    global _original_spawn_walker, _original_validate_token

    if _jac_server is None:
        return

    with _install_lock:
        if _original_spawn_walker is None:
            _original_spawn_walker = _jac_server.ExecutionHandler.spawn_walker

            def spawn_walker(self, name, fields, username):
                """Spawn a walker with the forwarded identity in the context."""
                identity = {}
                for field in IDENTITY_FIELDS:
                    value = fields.pop(field, None)
                    if value is not None:
                        identity[field[len("_jac_"):]] = value

                if identity:
                    request_context.set_context(identity)

                try:
                    return _original_spawn_walker(self, name, fields, username)
                finally:
                    if identity:
                        request_context.clear_context()

            _jac_server.ExecutionHandler.spawn_walker = spawn_walker

        if _original_validate_token is None:
            _original_validate_token = _jac_server.UserManager.validate_token

            def validate_token(self, token):
                """Accept both engine tokens and application JSON Web Tokens."""
                username = _original_validate_token(self, token)
                if username:
                    return username

                resolved = _resolve_engine_username(token)
                if resolved is None:
                    return None

                engine_username, token_data = resolved

                # Register the engine user on first sight so the walker runs
                # against its own root node rather than the guest root.
                if engine_username not in self._users:
                    self.create_user(engine_username, secrets.token_urlsafe(32))

                return engine_username

            _jac_server.UserManager.validate_token = validate_token


_install()
