# ⌘K open-by-ID (crema/api/search.py): naming prefixes → DocTypes, existence, read permission.
#   bench --site <site> run-tests --module crema.crema_home.test_search
import frappe
from frappe.tests import IntegrationTestCase

from crema.api import search


class TestFindByName(IntegrationTestCase):
	def setUp(self):
		search.clear_cache()

	def test_prefix_of_patterns(self):
		self.assertEqual(search._prefix("SAL-ORD-.YYYY.-"), "SAL-ORD-")
		self.assertEqual(search._prefix("format:PO-{YYYY}-{####}"), "PO-")
		self.assertEqual(search._prefix("TODO-.#####"), "TODO-")

	def test_not_an_id(self):
		for text in ("hello world", "12345", "", "a" * 200):
			self.assertEqual(search.find_by_name(text), [], text)

	def test_unknown_id(self):
		self.assertEqual(search.find_by_name("ZZQ-NOPE-2099-00001"), [])

	def test_finds_a_series_document(self):
		# any document of a DocType with a naming series on this site
		series = frappe.get_all(
			"DocField",
			filters={"fieldname": "naming_series", "parenttype": "DocType"},
			pluck="parent",
			limit=50,
		)
		for doctype in series:
			name = frappe.db.get_value(doctype, {}, "name")
			if not name:
				continue
			found = search.find_by_name(name)
			self.assertIn(
				{"doctype": doctype, "name": name},
				[{"doctype": f["doctype"], "name": f["name"]} for f in found],
			)
			self.assertTrue(search.find_by_name(name.lower()), "IDs match case-insensitively")
			return
		self.skipTest("no document with a naming series on this site")

	def test_respects_read_permission(self):
		series = frappe.get_all(
			"DocField",
			filters={"fieldname": "naming_series", "parenttype": "DocType"},
			pluck="parent",
			limit=50,
		)
		for doctype in series:
			name = frappe.db.get_value(doctype, {}, "name")
			if not name:
				continue
			with self.set_user("Guest"):
				self.assertEqual(search.find_by_name(name), [])
			return
		self.skipTest("no document with a naming series on this site")
