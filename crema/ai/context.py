"""What a request is: an MCP call (frappe/mcp/transport.py sets frappe.local.mcp_request), through the Claude client
(the bearer token belongs to the OAuth Client that Connect Claude made), and where Crema shows a document."""

from urllib.parse import quote

import frappe
from frappe.utils import cint, get_url

CLAUDE_CALLBACK = "https://claude.ai/api/mcp/auth_callback"
SETTINGS = "Crema AI Settings"


def is_mcp() -> bool:
	return bool(getattr(frappe.local, "mcp_request", None))


def setting(fieldname: str, default=None):
	"""A Crema AI Settings value; a setting never saved has its field default"""
	# get_single_value casts a missing Check to 0, so look for the stored row first
	stored = frappe.db.get_value("Singles", {"doctype": SETTINGS, "field": fieldname}, "value", order_by=None)
	if stored is None or stored == "":
		df = frappe.get_meta(SETTINGS).get_field(fieldname)
		return df.default if df and df.default is not None else default
	return frappe.db.get_single_value(SETTINGS, fieldname)


def drafts_only() -> bool:
	return bool(cint(setting("mcp_drafts_only", 1)))


def bearer_token() -> str | None:
	auth = frappe.get_request_header("Authorization") or ""
	parts = auth.split(None, 1)
	return parts[1].strip() if len(parts) == 2 and parts[0].lower() == "bearer" else None


def via_claude() -> bool:
	"""the request carries a token of the Claude OAuth client"""
	if not hasattr(frappe.local, "crema_via_claude"):
		token, client = bearer_token(), setting("claude_client")
		frappe.local.crema_via_claude = bool(
			token and client and frappe.db.get_value("OAuth Bearer Token", token, "client") == client
		)
	return frappe.local.crema_via_claude


def crema_base() -> str:
	return (setting("crema_url") or get_url()).rstrip("/")


def slug(doctype: str) -> str:
	"""Desk's frappe.router.slug: the DocType name in a URL"""
	return doctype.lower().replace(" ", "-")


def doc_url(doctype: str, name: str) -> str:
	return f"{crema_base()}/desk/{slug(doctype)}/{quote(str(name), safe='')}"
