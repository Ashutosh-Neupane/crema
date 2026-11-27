# Crema AI: drafts-only guard, "via Claude" notes, the activity log and Connect Claude.
#   bench --site <site> run-tests --app crema
import json

import frappe
from frappe.tests import IntegrationTestCase

from crema.ai import activity, connect, guard
from crema.ai.context import CLAUDE_CALLBACK, SETTINGS, doc_url, slug


class FakeResponse:
	def __init__(self, envelope: dict):
		self.body = json.dumps(envelope).encode()

	def get_data(self):
		return self.body


class McpRequest:
	"""what frappe/mcp/transport.py puts on frappe.local.mcp_request"""


def as_mcp(via_claude: bool = False):
	frappe.local.mcp_request = McpRequest()
	frappe.local.crema_via_claude = via_claude


def not_mcp():
	for attr in ("mcp_request", "crema_via_claude"):
		if hasattr(frappe.local, attr):
			delattr(frappe.local, attr)


class TestGuard(IntegrationTestCase):
	def setUp(self):
		# a rollback restores the row but not the cached single value, so each test sets what it needs
		frappe.db.set_single_value(SETTINGS, "mcp_drafts_only", 1)

	def tearDown(self):
		not_mcp()
		frappe.db.set_single_value(SETTINGS, "mcp_drafts_only", 1)
		frappe.db.rollback()

	def todo(self):
		return frappe.get_doc({"doctype": "ToDo", "description": "crema guard test"}).insert()

	def test_delete_refused_through_mcp(self):
		doc = self.todo()
		as_mcp()
		with self.assertRaises(guard.DraftsOnlyError) as err:
			frappe.delete_doc("ToDo", doc.name)
		self.assertIn("is done in Crema", str(err.exception))
		self.assertIn(f"/desk/todo/{doc.name}", str(err.exception))

	def test_submit_and_cancel_refused_through_mcp(self):
		doc = self.todo()
		as_mcp()
		for method in ("before_submit", "before_cancel"):
			with self.assertRaises(guard.DraftsOnlyError):
				guard.refuse_final_actions(doc, method)

	def test_allowed_outside_mcp_and_when_off(self):
		doc = self.todo()
		guard.refuse_final_actions(doc, "before_submit")  # no MCP request: nothing happens
		as_mcp()
		frappe.db.set_single_value(SETTINGS, "mcp_drafts_only", 0)
		frappe.delete_doc("ToDo", doc.name)
		self.assertFalse(frappe.db.exists("ToDo", doc.name))

	def test_via_claude_notes_once_per_request(self):
		as_mcp(via_claude=True)
		doc = self.todo()
		doc.description = "changed"
		doc.save()
		notes = frappe.get_all("Comment", filters={"reference_doctype": "ToDo", "reference_name": doc.name, "comment_type": "Info"}, pluck="content")
		self.assertEqual(notes.count("Created via Claude"), 1)
		self.assertNotIn("Updated via Claude", notes)  # same document instance, same request
		again = frappe.get_doc("ToDo", doc.name)
		again.description = "changed again"
		again.save()
		notes = frappe.get_all("Comment", filters={"reference_doctype": "ToDo", "reference_name": doc.name, "comment_type": "Info"}, pluck="content")
		self.assertIn("Updated via Claude", notes)

	def test_no_note_without_the_claude_client(self):
		as_mcp(via_claude=False)
		doc = self.todo()
		self.assertFalse(frappe.db.exists("Comment", {"reference_name": doc.name, "content": "Created via Claude"}))


class TestActivity(IntegrationTestCase):
	def tearDown(self):
		not_mcp()
		frappe.db.rollback()

	def test_read_result(self):
		ok = {"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": "{}"}], "structuredContent": {"name": "X-1"}}}
		self.assertEqual(activity.read_result(FakeResponse(ok)), ("Success", "", {"name": "X-1"}))
		refused = {"result": {"isError": True, "content": [{"type": "text", "text": "Submitting is done in Crema, not through Claude."}]}}
		self.assertEqual(activity.read_result(FakeResponse(refused))[0], "Refused")
		failed = {"result": {"isError": True, "content": [{"type": "text", "text": "boom"}]}}
		self.assertEqual(activity.read_result(FakeResponse(failed))[:2], ("Error", "boom"))
		rpc = {"error": {"code": -32600, "message": "bad"}}
		self.assertEqual(activity.read_result(FakeResponse(rpc))[:2], ("Error", "bad"))

	def test_write_log(self):
		todo = frappe.get_doc({"doctype": "ToDo", "description": "crema log test"}).insert()
		as_mcp(via_claude=True)
		call = {"t0": 0, "params": {"name": "create_document", "arguments": {"doctype": "ToDo", "doc": {"description": "x"}}}}
		envelope = {"result": {"content": [], "structuredContent": {"name": todo.name}}}
		activity.write_log(call, FakeResponse(envelope))
		row = frappe.get_last_doc("Crema AI Log")
		self.assertEqual((row.tool, row.result, row.reference_doctype, row.reference_name, row.via_claude, row.user), ("create_document", "Success", "ToDo", todo.name, 1, frappe.session.user))


class TestConnect(IntegrationTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_public_https(self):
		self.assertTrue(connect.public_https("https://erp.example.com")[0])
		for url in ("http://erp.example.com", "https://erp.example.com:8443", "https://site.localhost", "https://192.168.1.5", "https://127.0.0.1"):
			self.assertFalse(connect.public_https(url)[0], url)

	def test_links(self):
		self.assertEqual(slug("Sales Order"), "sales-order")
		self.assertTrue(doc_url("Sales Order", "SO/1").endswith("/desk/sales-order/SO%2F1"))

	def test_status_and_fixes(self):
		frappe.db.set_single_value("OAuth Settings", "enable_dynamic_client_registration", 1)
		checks = {c["key"]: c for c in connect.status()["checks"]}
		self.assertFalse(checks["dcr_off"]["ok"])
		self.assertTrue(checks["dcr_off"]["fixable"])
		checks = {c["key"]: c for c in connect.fix("dcr_off")["checks"]}
		self.assertTrue(checks["dcr_off"]["ok"])
		with self.assertRaises(frappe.ValidationError):
			connect.fix("public_https")
		connect.fix("crema_url", "https://crema.example.com/desk/whatever")
		self.assertTrue(doc_url("ToDo", "T-1").startswith("https://crema.example.com/desk/todo/"))
		with self.assertRaises(frappe.ValidationError):
			connect.fix("crema_url", "javascript:alert(1)")

	def test_create_claude_client(self):
		frappe.db.set_single_value("OAuth Settings", "enable_dynamic_client_registration", 1)
		out = connect.create_claude_client(["System Manager"])
		self.assertTrue(out["client_id"] and out["client_secret"])
		client = connect.claude_client()
		self.assertEqual(client["roles"], ["System Manager"])
		self.assertTrue(client["redirect_ok"])
		self.assertEqual(frappe.db.get_single_value(SETTINGS, "claude_client"), client["name"])
		self.assertFalse(frappe.db.get_single_value("OAuth Settings", "enable_dynamic_client_registration"))
		# a second call updates the same client
		connect.create_claude_client(["System Manager", "Accounts User"])
		self.assertEqual(frappe.db.count("OAuth Client", {"redirect_uris": ["like", f"%{CLAUDE_CALLBACK}%"]}), 1)

	def test_my_apps_and_revoke(self):
		out = connect.create_claude_client([])
		client = connect.claude_client()["name"]
		token = frappe.get_doc(
			{"doctype": "OAuth Bearer Token", "client": client, "user": "Administrator", "scopes": "all openid", "access_token": frappe.generate_hash(length=20), "expires_in": 3600, "expiration_time": frappe.utils.add_to_date(None, hours=1), "status": "Active"}
		).insert(ignore_permissions=True)
		apps = connect.my_apps()
		self.assertIn("Claude", [a["app_name"] for a in apps])
		self.assertIn(token.name, [c.name for c in connect.connections()])
		self.assertEqual(connect.revoke_my_app(client), 1)
		self.assertFalse(frappe.db.exists("OAuth Bearer Token", token.name))
		self.assertTrue(out["client_id"])

	def test_personal_key(self):
		out = connect.generate_my_key()
		self.assertEqual(out["header"], f"Authorization: token {out['api_key']}:{out['api_secret']}")
		self.assertTrue(connect.my_key()["has_secret"])
		self.assertFalse(connect.revoke_my_key()["has_secret"])

	def test_personal_key_needs_a_role(self):
		user = frappe.get_doc({"doctype": "User", "email": "crema-ai-test@example.com", "first_name": "Crema", "send_welcome_email": 0, "roles": [{"role": "Desk User"}]}).insert(ignore_permissions=True)
		frappe.set_user(user.name)
		self.assertFalse(connect.my_key()["allowed"])
		with self.assertRaises(frappe.PermissionError):
			connect.generate_my_key()
