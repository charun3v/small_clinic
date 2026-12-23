from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from .models import User


def roles_required(*allowed_roles):
    """Enforce RBAC server-side. Superusers and Admin role always pass."""

    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            user = request.user
            if user.is_superuser or user.role == User.Role.ADMIN or user.role in allowed_roles:
                return view_func(request, *args, **kwargs)
            return render(
                request,
                "403.html",
                {
                    "page_title": "Access Denied",
                    "required_roles": [User.Role(r).label for r in allowed_roles],
                },
                status=403,
            )

        return _wrapped

    return decorator


def require_roles_or_403(user, *allowed_roles):
    if user.is_superuser or user.role == User.Role.ADMIN or user.role in allowed_roles:
        return
    raise PermissionDenied("You do not have permission to perform this action.")
