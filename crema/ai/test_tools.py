# Crema's tools for Claude (crema/ai/tools.py) on seeded data: matching, prices and stock, drafts, analysis, reports,
# and that a user without permissions gets nothing.
#   bench --site <site> run-tests --module crema.ai.test_tools
import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_months, nowdate

from crema.ai import tools


def uid(prefix: str) -> str:
	return f"{prefix} {frappe.generate_hash(length=6)}"


class ToolsTestCase(IntegrationTestCase):
	"""seeds one company's worth of records per test; everything is rolled back"""

	def setUp(self):
		frappe.set_user("Administrator")
		self.company = tools._company()
		self.warehouse = frappe.get_all("Warehouse", filters={"company": self.company, "is_group": 0}, pluck="name", order_by="creation", limit=1)[0]
		self.group = frappe.get_all("Item Group", filters={"is_group": 0}, pluck="name", limit=1)[0]

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def item(self, **values) -> str:
		code = uid("CRT")
		doc = frappe.get_doc(
			{"doctype": "Item", "item_code": code, "item_name": values.pop("item_name", code), "item_group": self.group, "stock_uom": "Nos", "is_stock_item": 0, **values}
		).insert()
		return doc.name

	def supplier(self, **values) -> str:
		group = frappe.get_all("Supplier Group", filters={"is_group": 0}, pluck="name", limit=1)[0]
		return frappe.get_doc({"doctype": "Supplier", "supplier_name": uid("CRT Supplier"), "supplier_group": group, **values}).insert().name

	def customer(self) -> str:
		return frappe.get_doc({"doctype": "Customer", "customer_name": uid("CRT Customer"), "customer_type": "Company"}).insert().name

	def invoice(self, customer: str, item: str, qty: float, rate: float, posting_date: str):
		return (
			frappe.get_doc(
				{
					"doctype": "Sales Invoice",
					"customer": customer,
					"company": self.company,
					"posting_date": posting_date,
					"set_posting_time": 1,
					"due_date": posting_date,
					"items": [{"item_code": item, "qty": qty, "rate": rate}],
				}
			)
			.insert()
			.submit()
		)


class TestMatching(ToolsTestCase):
	def test_lines_by_barcode_part_number_code_and_search(self):
		supplier = self.supplier()
		barcoded = self.item(item_name="Crema Barcode Widget", barcodes=[{"barcode": "8901234567897"}])
		part = self.item(item_name="Crema Hex Bolt", supplier_items=[{"supplier": supplier, "supplier_part_no": "HB-M8-40"}])
		named = self.item(item_name="Crema Galvanised Washer Pack")

		res = tools.match_lines(["8901234567897", "HB-M8-40 x 12", f"{named}", "3 x Crema Galvanised Washer Pack", "nothing like this zzqx"], supplier=supplier)
		rows = res["rows"]
		self.assertEqual((rows[0]["status"], rows[0]["item_code"], rows[0]["matched_by"]), ("matched", barcoded, "barcode"))
		self.assertEqual((rows[1]["item_code"], rows[1]["matched_by"], rows[1]["qty"]), (part, "supplier part no.", 12))
		self.assertEqual((rows[2]["item_code"], rows[2]["matched_by"]), (named, "item code"))
		self.assertEqual((rows[3]["item_code"], rows[3]["qty"]), (named, 3))
		self.assertEqual(rows[4]["status"], "no match")
		self.assertEqual(res["summary"]["matched"], 4)

	def test_unclear_line_offers_candidates(self):
		a = self.item(item_name="Crema Desk Lamp Black")
		b = self.item(item_name="Crema Desk Lamp White")
		row = tools.match_lines(["Crema Desk Lamp"])["rows"][0]
		self.assertEqual(row["status"], "unclear")
		self.assertEqual({c["item_code"] for c in row["candidates"]} & {a, b}, {a, b})
		self.assertNotIn("item_code", row)

	def test_purchase_lines_skip_items_not_bought(self):
		supplier = self.supplier()
		code = self.item(item_name="Crema Sell Only Thing", is_purchase_item=0)
		self.assertEqual(tools.match_lines([code], supplier=supplier)["rows"][0]["status"], "no match")
		self.assertEqual(tools.match_lines([code])["rows"][0]["status"], "matched")

	def test_party_by_tax_id_email_and_name(self):
		tax = uid("TAX").replace(" ", "")
		supplier = self.supplier(tax_id=tax)
		email = f"{frappe.generate_hash(length=8)}@example.com"
		contact = frappe.get_doc({"doctype": "Contact", "first_name": "Crema", "email_ids": [{"email_id": email, "is_primary": 1}], "links": [{"link_doctype": "Supplier", "link_name": supplier}]})
		contact.insert()
		name = frappe.db.get_value("Supplier", supplier, "supplier_name")

		for text, how in ((tax, "tax id"), (email, "contact"), (name, "name")):
			res = tools.match_party(text, "Supplier")
			self.assertEqual((res["status"], res["party"], res["matched_by"]), ("matched", supplier, how), text)
		self.assertEqual(tools.match_party("zzqx no such party", "Supplier")["status"], "no match")
		with self.assertRaises(frappe.ValidationError):
			tools.match_party("x", "Employee")


class TestPricesAndDrafts(ToolsTestCase):
	def test_price_and_stock_uses_the_price_list(self):
		code = self.item(item_name="Crema Priced Mug")
		price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list")
		frappe.get_doc({"doctype": "Item Price", "item_code": code, "price_list": price_list, "price_list_rate": 250}).insert()
		row = tools.price_and_stock([{"item_code": code, "qty": 4}])["rows"][0]
		self.assertEqual((row["rate"], row["price_list_rate"], row["qty"]), (250, 250, 4))
		self.assertEqual((row["actual_qty"], row["projected_qty"]), (0, 0))

	def test_drafts_are_only_drafts(self):
		code = self.item(item_name="Crema Draft Item", is_stock_item=1)
		customer, supplier = self.customer(), self.supplier()
		line = [{"item_code": code, "qty": 2, "rate": 40}]
		made = [
			tools.draft_sales_order(customer, line),
			tools.draft_quotation(customer, line),
			tools.draft_purchase_order(supplier, line, warehouse=self.warehouse),
			tools.draft_purchase_invoice(supplier, line, bill_no="CRT-1"),
			tools.draft_material_request(line, warehouse=self.warehouse),
		]
		for res in made:
			doc = frappe.get_doc(res["doctype"], res["name"])
			self.assertEqual(doc.docstatus, 0, res["doctype"])
			self.assertEqual(doc.items[0].qty, 2)
			self.assertIn(f"/desk/{frappe.scrub(res['doctype']).replace('_', '-')}/", res["crema_url"])
		self.assertEqual(made[0]["grand_total"], 80)

	def test_draft_says_which_items_have_no_price(self):
		code = self.item(item_name="Crema Unpriced Item")
		res = tools.draft_purchase_order(self.supplier(), [{"item_code": code, "qty": 1}])
		self.assertEqual(res["without_rate"], [code])
		self.assertIn(code, res["warning"])


class TestAnalysis(ToolsTestCase):
	def test_reorder_suggests_an_item_below_its_level(self):
		code = self.item(
			item_name="Crema Low Stock Item",
			is_stock_item=1,
			reorder_levels=[{"warehouse": self.warehouse, "warehouse_reorder_level": 10, "warehouse_reorder_qty": 20, "material_request_type": "Purchase"}],
		)
		frappe.get_doc(
			{"doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "company": self.company, "items": [{"item_code": code, "qty": 5, "t_warehouse": self.warehouse, "basic_rate": 10}]}
		).insert().submit()
		rows = {r["item_code"]: r for r in tools.reorder_suggestions(warehouse=self.warehouse, item_group=self.group)["rows"]}
		self.assertIn(code, rows)
		self.assertEqual((rows[code]["projected_qty"], rows[code]["reorder_level"], rows[code]["suggested_qty"]), (5, 10, 20))
		self.assertIn("reorder level", rows[code]["reason"])

	def test_item_sales_trend_by_month(self):
		code, customer = self.item(item_name="Crema Trend Item"), self.customer()
		self.invoice(customer, code, 3, 100, nowdate())
		self.invoice(customer, code, 2, 100, add_months(nowdate(), -12))
		res = tools.item_sales_trend(code, months=3)
		this_month = res["rows"][-1]
		self.assertEqual(len(res["rows"]), 3)
		self.assertEqual((this_month["qty"], this_month["amount"], this_month["last_year_qty"]), (3, 300, 2))
		self.assertEqual(this_month["change_pct"], 50.0)

	def test_customer_slowdown_flags_a_customer_who_stopped(self):
		code, customer = self.item(item_name="Crema Slowdown Item"), self.customer()
		for months_ago in (6, 5, 4):
			self.invoice(customer, code, 1, 1000, add_days(add_months(nowdate(), -months_ago), 1))
		rows = {r["customer"]: r for r in tools.customer_slowdown(months=3)["rows"]}
		self.assertIn(customer, rows)
		self.assertEqual((rows[customer]["recent_amount"], rows[customer]["drop_pct"]), (0, 100.0))

	def test_run_report_returns_named_columns_and_caps_rows(self):
		res = tools.run_report("Stock Balance", {"company": self.company, "from_date": add_months(nowdate(), -1), "to_date": nowdate()})
		fieldnames = {c["fieldname"] for c in res["columns"]}
		self.assertTrue({"item_code", "bal_qty"} <= fieldnames)
		self.assertLessEqual(len(res["rows"]), tools.LIMIT)
		if res["rows"]:
			self.assertTrue(set(res["rows"][0]) <= fieldnames)


class TestPermissions(ToolsTestCase):
	def test_a_user_without_roles_reads_and_drafts_nothing(self):
		code = self.item(item_name="Crema Hidden Item")
		email = f"crt-{frappe.generate_hash(length=8)}@example.com"
		frappe.get_doc({"doctype": "User", "email": email, "first_name": "Crema", "send_welcome_email": 0}).insert()
		frappe.set_user(email)
		with self.assertRaises(frappe.PermissionError):
			tools.match_lines([code])
		with self.assertRaises(frappe.PermissionError):
			tools.customer_slowdown()
		with self.assertRaises(frappe.PermissionError):
			tools.draft_quotation("anyone", [{"item_code": code, "qty": 1}])
