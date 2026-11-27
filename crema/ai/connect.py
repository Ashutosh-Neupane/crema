"""Connect Claude (docs/PHASE2_DESIGN.md § 5.14): the checks a site needs before Claude can connect over MCP, one-click
fixes, the dedicated "Claude" OAuth client, everyone's own connected apps, the System Manager's view of Claude
connections, and a personal API key for Claude Code / Claude Desktop on one computer."""

import ipaddress
from urllib.parse import urlparse

import frappe
from frappe import _
from frappe.utils import get_url
from frappe.utils.password import remove_encrypted_password

from crema.ai.context import CLAUDE_CALLBACK, SETTINGS, crema_base, drafts_only, setting

AGENT_INSTRUCTIONS = """You are working in this company's ERP (Frappe / ERPNext) as the signed-in user, with that user's permissions.
- Create and edit drafts only. People submit, cancel and delete in Crema; when asked to do one of those, say so and give the link.
- Before creating a document, ask when an item, party, quantity or date is unclear, and show the candidates you found.
- After creating or changing a document, reply with its link in Crema: {crema}/desk/<doctype in lower case, spaces as dashes>/<name>.
- Numbers you report come from the site (reports, counts, documents); don't estimate them."""


def mcp_url() -> str:
	return f"{get_url().rstrip('/')}/api/v2/mcp"


def public_https(url: str) -> tuple[bool, str]:
	"""Claude's cloud reaches the site: https on 443 at a public host name"""
	parsed = urlparse(url)
	host = parsed.hostname or ""
	if parsed.scheme != "https":
		return False, _("The site is served over {0}. Claude needs HTTPS.").format(parsed.scheme or "?")
	if parsed.port not in (None, 443):
		return False, _("The site uses port {0}. Claude connects on 443 only.").format(parsed.port)
	if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".test")):
		return False, _("{0} is not on the public internet.").format(host)
	try:
		ip = ipaddress.ip_address(host)
		if ip.is_private or ip.is_loopback or ip.is_link_local:
			return False, _("{0} is a private address.").format(host)
	except ValueError:
		pass
	return True, _("{0} is public HTTPS.").format(host)


def claude_client() -> dict | None:
	name = setting("claude_client")
	if not name or not frappe.db.exists("OAuth Client", name):
		rows = frappe.get_all("OAuth Client", filters={"redirect_uris": ["like", f"%{CLAUDE_CALLBACK}%"]}, pluck="name", limit=1)
		name = rows[0] if rows else None
	if not name:
		return None
	client = frappe.get_doc("OAuth Client", name)
	return {
		"name": client.name,
		"client_id": client.client_id,
		"app_name": client.app_name,
		"roles": [r.role for r in client.allowed_roles],
		"redirect_ok": CLAUDE_CALLBACK in (client.redirect_uris or ""),
	}


def checks() -> list[dict]:
	system = frappe.get_cached_doc("System Settings")
	oauth = frappe.get_cached_doc("OAuth Settings")
	client = claude_client()
	https_ok, https_detail = public_https(get_url())
	rows = [
		("public_https", _("Site URL is public HTTPS"), https_ok, https_detail, False),
		("mcp_enabled", _("MCP is on"), bool(system.enable_mcp), _("System Settings → AI Agents → Enable MCP"), True),
		(
			"oauth_metadata",
			_("OAuth metadata is published"),
			bool(oauth.show_auth_server_metadata and oauth.show_protected_resource_metadata),
			_("OAuth Settings: authorization server and protected resource metadata"),
			True,
		),
		(
			"claude_client",
			_("Claude client exists with Claude's callback"),
			bool(client and client["redirect_ok"]),
			client["client_id"] if client else _("Not created yet"),
			False,
		),
		(
			"dcr_off",
			_("Dynamic client registration is off"),
			not oauth.enable_dynamic_client_registration,
			_("Open to anyone on the internet when on; the Claude client replaces it"),
			True,
		),
		("agent_instructions", _("Agent instructions are set"), bool((system.agent_instructions or "").strip()), _("Sent to Claude when it connects"), True),
		("drafts_only", _("Drafts only through Claude"), drafts_only(), _("Submit, cancel and delete stay in Crema"), True),
		("crema_url", _("Crema's address is set"), bool(setting("crema_url")), crema_base(), True),
	]
	return [{"key": k, "label": label, "ok": ok, "detail": detail, "fixable": fixable and not ok} for k, label, ok, detail, fixable in rows]


@frappe.whitelist()
def status() -> dict:
	frappe.only_for("System Manager")
	return {"mcp_url": mcp_url(), "callback": CLAUDE_CALLBACK, "checks": checks(), "client": claude_client(), "agent_instructions": recommended_instructions()}


def recommended_instructions() -> str:
	return AGENT_INSTRUCTIONS.format(crema=crema_base())


@frappe.whitelist(methods=["POST"])
def fix(check: str, value: str | None = None) -> dict:
	"""value: for crema_url, the address Crema is opened at (the page sends its own origin)"""
	frappe.only_for("System Manager")
	if check == "crema_url":
		parsed = urlparse(value or "")
		if parsed.scheme not in ("http", "https") or not parsed.netloc:
			frappe.throw(_("Crema's address must be an http(s) URL"))
		frappe.db.set_single_value(SETTINGS, "crema_url", f"{parsed.scheme}://{parsed.netloc}")
	elif check == "mcp_enabled":
		frappe.db.set_single_value("System Settings", "enable_mcp", 1)
	elif check == "oauth_metadata":
		frappe.db.set_single_value("OAuth Settings", {"show_auth_server_metadata": 1, "show_protected_resource_metadata": 1})
	elif check == "dcr_off":
		frappe.db.set_single_value("OAuth Settings", "enable_dynamic_client_registration", 0)
	elif check == "agent_instructions":
		frappe.db.set_single_value("System Settings", "agent_instructions", recommended_instructions())
	elif check == "drafts_only":
		frappe.db.set_single_value(SETTINGS, "mcp_drafts_only", 1)
	else:
		frappe.throw(_("Nothing to fix for {0}").format(check))
	frappe.clear_cache()
	return status()


@frappe.whitelist(methods=["POST"])
def create_claude_client(roles: list[str] | str | None = None) -> dict:
	"""Create (or update) the one "Claude" OAuth client; returns its id and secret. Turns dynamic registration off."""
	frappe.only_for("System Manager")
	roles = frappe.parse_json(roles) if isinstance(roles, str) else (roles or [])
	for role in roles:
		if not frappe.db.exists("Role", role):
			frappe.throw(_("Role {0} does not exist").format(role))
	existing = claude_client()
	client = frappe.get_doc("OAuth Client", existing["name"]) if existing else frappe.new_doc("OAuth Client")
	client.update(
		{
			"app_name": "Claude",
			"redirect_uris": CLAUDE_CALLBACK,
			"default_redirect_uri": CLAUDE_CALLBACK,
			"grant_type": "Authorization Code",
			"response_type": "Code",
			"scopes": "all openid",
			"skip_authorization": 0,
		}
	)
	client.set("allowed_roles", [{"role": r} for r in roles])
	client.save()
	frappe.db.set_single_value(SETTINGS, "claude_client", client.name)
	frappe.db.set_single_value("OAuth Settings", "enable_dynamic_client_registration", 0)
	return {"client_id": client.client_id, "client_secret": client.client_secret, "mcp_url": mcp_url(), "callback": CLAUDE_CALLBACK}


@frappe.whitelist()
def connections() -> list[dict]:
	"""every sign-in to the Claude client (System Manager)"""
	frappe.only_for("System Manager")
	client = claude_client()
	if not client:
		return []
	return frappe.get_all(
		"OAuth Bearer Token",
		filters={"client": client["name"]},
		fields=["name", "user", "creation", "modified", "expiration_time", "status"],
		order_by="modified desc",
		limit=200,
	)


@frappe.whitelist(methods=["POST"])
def revoke_connection(name: str | None = None, all: bool | int = False) -> int:
	"""delete one Claude token, or all of them (as Frappe's /third_party_apps delete_client does for one user)"""
	frappe.only_for("System Manager")
	client = claude_client()
	if not client:
		return 0
	filters = {"client": client["name"]} if frappe.utils.cint(all) else {"client": client["name"], "name": name}
	tokens = frappe.get_all("OAuth Bearer Token", filters=filters, pluck="name")
	for token in tokens:
		frappe.delete_doc("OAuth Bearer Token", token, ignore_permissions=True)
	return len(tokens)


@frappe.whitelist()
def my_apps() -> list[dict]:
	"""the apps the session user signed in to (Frappe's /third_party_apps, with last use)"""
	apps: dict[str, dict] = {}
	for t in frappe.get_all("OAuth Bearer Token", filters={"user": frappe.session.user}, fields=["client", "creation", "modified"]):
		app = apps.setdefault(t.client, {"client": t.client, "connected": t.creation, "last_used": t.modified, "tokens": 0})
		app["connected"] = min(app["connected"], t.creation)
		app["last_used"] = max(app["last_used"], t.modified)
		app["tokens"] += 1
	for app in apps.values():
		app["app_name"] = frappe.db.get_value("OAuth Client", app["client"], "app_name") or app["client"]
	return sorted(apps.values(), key=lambda a: a["last_used"], reverse=True)


@frappe.whitelist(methods=["POST"])
def revoke_my_app(client: str) -> int:
	tokens = frappe.get_all("OAuth Bearer Token", filters={"user": frappe.session.user, "client": client}, pluck="name")
	for token in tokens:
		frappe.delete_doc("OAuth Bearer Token", token, ignore_permissions=True)
	return len(tokens)


def may_have_key() -> bool:
	roles = set(frappe.get_roles())
	if "System Manager" in roles:
		return True
	allowed = {r.role for r in frappe.get_cached_doc(SETTINGS).local_key_roles}
	return bool(roles & allowed)


@frappe.whitelist()
def my_key() -> dict:
	"""On this computer: the MCP URL and whether the user has an API key (never the secret)"""
	user = frappe.get_doc("User", frappe.session.user)
	return {"mcp_url": mcp_url(), "allowed": may_have_key(), "api_key": user.api_key, "has_secret": bool(user.api_key and user.get_password("api_secret", raise_exception=False))}


@frappe.whitelist(methods=["POST"])
def generate_my_key() -> dict:
	"""a new API secret for the session user only (Frappe's generate_keys is System Manager only); shown once"""
	if frappe.session.user == "Guest" or not may_have_key():
		frappe.throw(_("Your role may not create an API key for Claude"), frappe.PermissionError)
	user = frappe.get_doc("User", frappe.session.user)
	if not user.api_key:
		user.api_key = frappe.generate_hash(length=15)
	secret = frappe.generate_hash(length=15)
	user.api_secret = secret
	user.save(ignore_permissions=True)
	return {"api_key": user.api_key, "api_secret": secret, "header": f"Authorization: token {user.api_key}:{secret}", "mcp_url": mcp_url()}


@frappe.whitelist(methods=["POST"])
def revoke_my_key() -> dict:
	# a Password field set to None keeps the stored secret; remove it from __Auth
	remove_encrypted_password("User", frappe.session.user, "api_secret")
	return my_key()
