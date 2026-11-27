"""Drafts only through Claude (docs/PHASE2_DESIGN.md § 5.14). For a request that comes through MCP, submitting,
cancelling and deleting are refused with a link to the document in Crema, where people do those. Changes made through
the Claude client get a "via Claude" note on the document's timeline (Frappe itself records only the user)."""

import frappe
from frappe import _

from crema.ai.context import doc_url, drafts_only, is_mcp, via_claude

# records about records: never refused, never noted
SKIP = frozenset({"Comment", "Version", "Activity Log", "Crema AI Log", "Communication", "OAuth Bearer Token"})
ACTIONS = {"before_submit": _("Submitting"), "before_cancel": _("Cancelling"), "on_trash": _("Deleting")}


class DraftsOnlyError(frappe.PermissionError):
	pass


def refuse_final_actions(doc, method=None):
	if not is_mcp() or doc.doctype in SKIP or not drafts_only():
		return
	action = ACTIONS.get(method, _("This"))
	frappe.throw(
		_("{0} is done in Crema, not through Claude. Open {1} {2} in Crema to do it: {3}").format(
			action, _(doc.doctype), doc.name, doc_url(doc.doctype, doc.name)
		),
		DraftsOnlyError,
		title=_("Drafts only"),
	)


def note_via_claude(doc, method=None):
	if not is_mcp() or doc.doctype in SKIP or doc.meta.istable or doc.flags.crema_noted or not via_claude():
		return
	# an insert also runs on_update: one note per document and request
	doc.flags.crema_noted = True
	doc.add_comment("Info", _("Created via Claude") if method == "after_insert" else _("Updated via Claude"))
