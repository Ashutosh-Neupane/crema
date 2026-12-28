"""Frappe's /desk opens Crema when Crema is in front of the site (crema-desk docs/DEPLOY.md, docs/PHASE3_PLAN.md).

When Crema AI Settings → Crema URL names a Crema on another host, a browser that opens this site's /desk (a bookmark, a
link in an email or a notification, /app which Frappe sends to /desk) is sent to the same URL on Crema, which reads
Desk's URLs as they are. Classic Desk stays one click away: /desk?classic=1 keeps this browser on Desk (a cookie) and
/desk?classic=0 goes back to Crema.

Not redirected:
- requests from Crema itself (`X-Crema` header): Crema reads the Desk boot and serves Desk pages from /desk;
- one server behind nginx, where Crema already owns /desk and leaves Crema URL empty;
- anything but a GET of /desk or /desk/…
"""

from urllib.parse import urlparse

import frappe
from werkzeug.exceptions import HTTPException
from werkzeug.utils import redirect

CLASSIC_COOKIE = "crema_classic"


def _crema_url() -> str:
	from crema.ai.context import setting

	return (setting("crema_url") or "").strip().rstrip("/")


def target(path: str, query: str, host: str, crema_url: str) -> str | None:
	"""the Crema URL for this /desk request, or None to serve Desk"""
	if not crema_url or not (path == "/desk" or path.startswith("/desk/")):
		return None
	parsed = urlparse(crema_url)
	if parsed.scheme not in ("http", "https") or not parsed.netloc:
		return None
	# Crema on this very host means nginx already routes /desk to it; a redirect would loop
	if parsed.netloc.lower() == (host or "").lower():
		return None
	return f"{crema_url}{path}{'?' + query if query else ''}"


def before_request():
	request = getattr(frappe.local, "request", None)
	if not request or request.method != "GET" or request.headers.get("X-Crema"):
		return
	if not (request.path == "/desk" or request.path.startswith("/desk/")):
		return
	classic = request.args.get("classic")
	if classic == "1":
		frappe.local.crema_classic = "1"
		return
	if classic != "0" and request.cookies.get(CLASSIC_COOKIE) == "1":
		return
	if classic == "0":
		frappe.local.crema_classic = "0"
	query = "&".join(p for p in request.query_string.decode().split("&") if p and not p.startswith("classic="))
	to = target(request.path, query, request.host, _crema_url())
	if to:
		response = redirect(to, 302)
		if classic == "0":
			response.delete_cookie(CLASSIC_COOKIE)
		raise HTTPException(response=response)


def after_request(response=None, request=None):
	choice = getattr(frappe.local, "crema_classic", None)
	if response is None or choice is None:
		return
	if choice == "1":
		response.set_cookie(CLASSIC_COOKIE, "1", max_age=365 * 24 * 3600, samesite="Lax", httponly=True)
	else:
		response.delete_cookie(CLASSIC_COOKIE)
