"""AI activity: one Crema AI Log row per MCP tool call (who, which tool, which document, the result), written after
the request (frappe.app runs after_request hooks on success and on errors, after the rollback)."""

import json
import time

import frappe
from frappe.utils import cint

from crema.ai.context import setting, via_claude

MCP_PATH = "/api/v2/mcp"


def before_request():
	request = getattr(frappe.local, "request", None)
	if not request or request.path != MCP_PATH or request.method != "POST":
		return
	try:
		payload = json.loads(request.get_data(cache=True) or b"{}")
	except ValueError:
		return
	if isinstance(payload, dict) and payload.get("method") == "tools/call":
		frappe.local.crema_mcp_call = {"t0": time.monotonic(), "params": payload.get("params") or {}}


def after_request(response=None, request=None):
	call = getattr(frappe.local, "crema_mcp_call", None)
	if not call or frappe.session.user == "Guest":
		return
	try:
		if not cint(setting("log_mcp", 1)):
			return
		write_log(call, response)
		frappe.db.commit()
	except Exception:
		frappe.log_error("Crema AI activity log")


def read_result(response) -> tuple[str, str, dict]:
	"""(result, message, structured content) from a JSON-RPC response"""
	try:
		envelope = json.loads(response.get_data()) if response is not None else {}
	except ValueError:
		envelope = {}
	if envelope.get("error"):
		return "Error", str(envelope["error"].get("message") or ""), {}
	result = envelope.get("result") or {}
	text = " ".join(c.get("text", "") for c in result.get("content") or [] if c.get("type") == "text")
	if result.get("isError"):
		return ("Refused" if "is done in Crema" in text else "Error"), text, {}
	structured = result.get("structuredContent")
	return "Success", "", structured if isinstance(structured, dict) else {}


def write_log(call: dict, response):
	params = call["params"]
	args = params.get("arguments") or {}
	result, message, structured = read_result(response)
	# call_method returns the method's value under "result": a crema.ai.tools.draft_* names the draft it made
	inner = structured.get("result") if isinstance(structured.get("result"), dict) else {}
	doctype = next((d for d in (args.get("doctype"), inner.get("doctype")) if isinstance(d, str) and d), None)
	name = args.get("name") or structured.get("name") or inner.get("name")
	frappe.get_doc(
		{
			"doctype": "Crema AI Log",
			"user": frappe.session.user,
			"tool": str(params.get("name") or "")[:140],
			"result": result,
			"via_claude": 1 if via_claude() else 0,
			"reference_doctype": doctype if doctype and frappe.db.exists("DocType", doctype) else None,
			"reference_name": str(name)[:140] if name and doctype else None,
			"method": str(args.get("method") or "")[:140] or None,
			"duration_ms": int((time.monotonic() - call["t0"]) * 1000),
			"arguments": json.dumps(args, default=str, indent=1)[:20000],
			"message": message[:2000] or None,
		}
	).insert(ignore_permissions=True)
