# The home's server-side learning (crema/api/home.py): usage profile, role prior, role defaults, drafts from Claude.
#   bench --site <site> run-tests --module crema.crema_home.test_home
import json

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, now_datetime, nowdate

from crema.ai import tools
from crema.api import home


def make_user(*roles: str) -> str:
	email = f"crt-home-{frappe.generate_hash(length=8)}@example.com"
	user = frappe.get_doc({"doctype": "User", "email": email, "first_name": "Crema", "send_welcome_email": 0})
	user.insert()
	user.add_roles(*roles)
	return email


def make_role() -> str:
	return frappe.get_doc({"doctype": "Role", "role_name": f"CRT Home {frappe.generate_hash(length=6)}", "desk_access": 1}).insert().name


def visit(user: str, route: str, days_ago: int = 0, times: int = 1):
	for _ in range(times):
		name = frappe.get_doc({"doctype": "Route History", "user": user, "route": route}).insert(ignore_permissions=True).name
		frappe.db.set_value("Route History", name, "creation", add_days(now_datetime(), -days_ago), update_modified=False)


class HomeTestCase(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		home.clear_role_defaults()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		home.clear_role_defaults()


class TestUsage(HomeTestCase):
	def test_parse_route(self):
		self.assertEqual(home.parse_route("List/Sales Order/List"), ("doctype", "Sales Order"))
		self.assertEqual(home.parse_route("Form/Item/SKU001"), ("doctype", "Item"))
		self.assertEqual(home.parse_route("Tree/Account"), ("doctype", "Account"))
		self.assertEqual(home.parse_route("query-report/Stock Balance"), ("report", "Stock Balance"))
		self.assertIsNone(home.parse_route("Workspaces/Home"))
		self.assertIsNone(home.parse_route("List"))

	def test_recent_use_outweighs_old_use(self):
		user = make_user("Sales User", "Stock User")
		visit(user, "List/Sales Order/List", days_ago=1, times=3)
		visit(user, "List/Item/List", days_ago=42, times=3)  # three half-lives ago: an eighth
		visit(user, "List/Item/List", days_ago=120, times=50)  # older than 90 days: ignored
		usage = home.compute_usage(user)
		self.assertEqual(usage["events"], 6)
		so, item = usage["doctypes"]["Sales Order"], usage["doctypes"]["Item"]
		self.assertAlmostEqual(so, 3 * 0.5 ** (1 / 14), places=3)
		self.assertAlmostEqual(item, 3 * 0.125, places=3)

	def test_only_doctypes_the_user_may_read(self):
		user = make_user("Sales User")
		visit(user, "List/Sales Order/List")
		visit(user, "List/Salary Slip/List")  # not readable by a Sales User
		self.assertEqual(set(home.compute_usage(user)["doctypes"]), {"Sales Order"})

	def test_profile_is_for_the_session_user(self):
		user = make_user("Sales User")
		visit(user, "List/Sales Order/List", times=2)
		frappe.set_user(user)
		profile = home.get_profile()
		self.assertIn("Sales Order", profile["usage"]["doctypes"])
		self.assertFalse(profile["can_publish"])


class TestRolePrior(HomeTestCase):
	def test_peers_with_the_same_roles_give_the_prior(self):
		role = make_role()
		new, peer_a, peer_b = make_user(role, "Sales User"), make_user(role, "Sales User"), make_user(role, "Sales User")
		other = make_user(role, "Sales User", "Stock User")  # different role set: not a peer
		visit(peer_a, "List/Sales Order/List")
		visit(peer_a, "List/Quotation/List")
		visit(peer_b, "List/Sales Order/List", times=5)
		visit(other, "List/Customer/List")
		prior = home.compute_prior(new)
		self.assertEqual(prior, {"Sales Order": 1.0, "Quotation": 0.5})

	def test_no_peers_no_prior(self):
		self.assertEqual(home.compute_prior(make_user(make_role(), "Sales User")), {})


class TestRoleDefaults(HomeTestCase):
	def test_highest_priority_default_applies(self):
		low, high = make_role(), make_role()
		home.publish_role_default(low, {"pinned": ["recent"], "hidden": []}, priority=1)
		home.publish_role_default(high, {"pinned": ["today"], "hidden": ["chart:x"]}, priority=5)
		user = make_user(low, high)
		self.assertEqual(home.role_default(user), {"role": high, "pinned": ["today"], "hidden": ["chart:x"]})
		self.assertEqual(home.role_default(make_user(low))["pinned"], ["recent"])
		self.assertIsNone(home.role_default(make_user("Sales User")))

	def test_publishing_again_replaces_the_layout(self):
		role = make_role()
		home.publish_role_default(role, json.dumps({"pinned": ["a"]}))
		home.publish_role_default(role, {"pinned": ["b"], "hidden": ["c"]})
		self.assertEqual(home.role_default(make_user(role)), {"role": role, "pinned": ["b"], "hidden": ["c"]})

	def test_only_a_system_manager_publishes(self):
		frappe.set_user(make_user("Sales User"))
		with self.assertRaises(frappe.PermissionError):
			home.publish_role_default("Sales User", {"pinned": ["recent"]})


class TestClaudeDrafts(HomeTestCase):
	def log(self, user: str, doctype: str, name: str, **extra):
		frappe.get_doc(
			{"doctype": "Crema AI Log", "user": user, "tool": "call_method", "result": "Success", "via_claude": 1, "reference_doctype": doctype, "reference_name": name, **extra}
		).insert(ignore_permissions=True)

	def test_drafts_claude_made_that_are_still_drafts(self):
		customer = frappe.get_all("Customer", pluck="name", limit=1)
		item = frappe.get_all("Item", filters={"is_sales_item": 1, "disabled": 0, "has_variants": 0}, pluck="name", limit=1)
		if not customer or not item:
			self.skipTest("needs a customer and a sales item")
		draft = tools.draft_quotation(customer[0], [{"item_code": item[0], "qty": 1, "rate": 10}])["name"]
		todo = frappe.get_doc({"doctype": "ToDo", "description": "made by Claude"}).insert().name
		self.log("Administrator", "Quotation", draft, method="crema.ai.tools.draft_quotation")
		self.log("Administrator", "ToDo", todo, tool="create_document")
		self.log("Administrator", "Quotation", draft, method="crema.ai.tools.match_lines")  # not a draft maker
		names = [d["name"] for d in home.claude_drafts("Administrator")]
		self.assertIn(draft, names)
		self.assertNotIn(todo, names)  # not submittable: nothing waits
		self.assertEqual(names.count(draft), 1)

		frappe.get_doc("Quotation", draft).submit()
		self.assertNotIn(draft, [d["name"] for d in home.claude_drafts("Administrator")])
