# Frappe's /desk → Crema (crema/desk_redirect.py)
#   bench --site <site> run-tests --module crema.crema_ai.test_desk_redirect
from frappe.tests import IntegrationTestCase

from crema.desk_redirect import target

CREMA = "https://crema.example.com"


class TestDeskRedirect(IntegrationTestCase):
	def test_desk_urls_go_to_the_same_url_on_crema(self):
		self.assertEqual(target("/desk", "", "erp.example.com", CREMA), f"{CREMA}/desk")
		self.assertEqual(target("/desk/sales-order/SO-1", "x=1", "erp.example.com", CREMA), f"{CREMA}/desk/sales-order/SO-1?x=1")

	def test_nothing_else_is_redirected(self):
		for path in ("/api/method/ping", "/desktop", "/app", "/login", "/files/a.png"):
			self.assertIsNone(target(path, "", "erp.example.com", CREMA), path)

	def test_no_crema_url_or_the_same_host_serves_desk(self):
		self.assertIsNone(target("/desk", "", "erp.example.com", ""))
		self.assertIsNone(target("/desk", "", "crema.example.com", CREMA))  # one server: nginx already routes /desk
		self.assertIsNone(target("/desk", "", "erp.example.com", "not a url"))
