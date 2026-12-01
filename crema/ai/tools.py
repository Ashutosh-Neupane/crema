"""Crema's tools for Claude (docs/PHASE2_DESIGN.md § 5.15). Plain whitelisted methods, so Frappe's MCP server finds
them with `search_methods` (its discovery reads these docstrings) and runs them with `call_method`, as the user who
connected: every read goes through permission-checked queries (frappe.get_list), drafts are inserted with the user's
own create permission, and nothing here submits. Numbers are worked out here, so a model only explains them; lists
stop at 50 rows and say how many there were.
"""

import json
import re
import statistics
from collections import defaultdict
from difflib import SequenceMatcher

import frappe
from frappe import _
from frappe.utils import add_days, add_months, ceil, cint, date_diff, flt, get_first_day, getdate, nowdate

from crema.ai.context import doc_url

LIMIT = 50


# ── shared ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _parse(value, default=None):
	"""JSON arguments arrive as strings over HTTP and as objects through MCP"""
	if value is None or value == "":
		return default
	if isinstance(value, str):
		try:
			return json.loads(value)
		except ValueError:
			return value
	return value


def _capped(rows: list, **extra) -> dict:
	return {"rows": rows[:LIMIT], "total": len(rows), "more": len(rows) > LIMIT, **extra}


def _company(company: str | None = None) -> str:
	company = company or frappe.defaults.get_user_default("Company") or frappe.db.get_single_value("Global Defaults", "default_company")
	if not company:
		companies = frappe.get_list("Company", pluck="name", limit=2)
		company = companies[0] if len(companies) == 1 else None
	if not company:
		frappe.throw(_("Say which company: this site has more than one."))
	return company


def _similarity(a: str, b: str) -> float:
	"""0..1; text that one name contains whole ("Summit Traders" in "Summit Traders Ltd.") counts as close"""
	a, b = (a or "").strip().lower(), (b or "").strip().lower()
	if not a or not b:
		return 0.0
	ratio = SequenceMatcher(None, a, b).ratio()
	if min(len(a), len(b)) >= 4 and (a in b or b in a):
		ratio = max(ratio, 0.95)
	return ratio


def _search(doctype: str, txt: str, filters: dict | None = None, limit: int = 5) -> list[dict]:
	"""Desk's link search (the DocType's search fields and permission query), as dicts"""
	from frappe.desk.search import search_widget

	results = search_widget(doctype, txt, filters=filters or {}, page_length=limit, as_dict=True) or []
	return [dict(r) for r in results]


# ── matching ────────────────────────────────────────────────────────────────────────────────────────────────────
QTY = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(?:x|×|pcs?|nos?|units?)?\s+(.+)$", re.I)
QTY_AFTER = re.compile(r"^(.+?)\s*(?:x|×|qty:?)\s*(\d+(?:\.\d+)?)\s*$", re.I)


def _split_line(line) -> tuple[str, float | None, dict]:
	"""a line is text ("10 x M8 bolts", "M8 bolts x 10") or {text | description, qty, rate, uom}"""
	if isinstance(line, dict):
		text = str(line.get("text") or line.get("description") or line.get("item") or "").strip()
		return text, flt(line["qty"]) if line.get("qty") not in (None, "") else None, line
	text = str(line or "").strip()
	if m := QTY.match(text):
		return m.group(2).strip(), flt(m.group(1)), {}
	if m := QTY_AFTER.match(text):
		return m.group(1).strip(), flt(m.group(2)), {}
	return text, None, {}


def _items(names: list[str], purpose: str | None) -> dict[str, dict]:
	"""the Items among `names` this user may read, enabled (and bought / sold, for that purpose)"""
	if not names:
		return {}
	filters = {"name": ["in", list(set(names))], "disabled": 0}
	if purpose == "buy":
		filters["is_purchase_item"] = 1
	elif purpose == "sell":
		filters["is_sales_item"] = 1
	rows = frappe.get_list("Item", filters=filters, fields=["name", "item_name", "stock_uom", "description"])
	return {r.name: r for r in rows}


def _match_one(text: str, supplier: str | None, purpose: str | None) -> dict:
	tokens = [t for t in re.split(r"[\s,;/]+", text) if t]
	found: list[tuple[str, float, str]] = []  # (item, score, how)

	codes = [t for t in tokens if t.isdigit() and len(t) >= 8]
	if codes:
		for r in frappe.get_list("Item", filters=[["Item Barcode", "barcode", "in", codes]], fields=["name"]):
			found.append((r.name, 1.0, "barcode"))
	if supplier and not found:
		parts = [*tokens, text]
		rows = frappe.get_list(
			"Item",
			filters=[["Item Supplier", "supplier", "=", supplier], ["Item Supplier", "supplier_part_no", "in", parts]],
			fields=["name"],
		)
		found += [(r.name, 0.95, "supplier part no.") for r in rows]
	if not found:
		exact = frappe.get_list("Item", filters={"name": ["in", [*tokens, text]]}, pluck="name")
		found += [(name, 0.9, "item code") for name in exact]
	if not found:
		for r in _search("Item", text, limit=5):
			name = r.get("name") or r.get("value")
			label = r.get("item_name") or r.get("description") or name
			score = max(_similarity(text, str(label)), _similarity(text, str(name))) * 0.85
			found.append((name, round(score, 2), "search"))

	items = _items([f[0] for f in found], purpose)
	best: dict[str, tuple[float, str]] = {}
	for name, score, how in found:
		if name in items and score > best.get(name, (-1, ""))[0]:
			best[name] = (score, how)
	ranked = sorted(best.items(), key=lambda kv: -kv[1][0])[:3]
	candidates = [
		{"item_code": n, "item_name": items[n].item_name, "uom": items[n].stock_uom, "score": s, "matched_by": how}
		for n, (s, how) in ranked
	]
	if not candidates:
		return {"status": "no match", "candidates": []}
	top = candidates[0]
	clear = top["score"] >= 0.75 and (len(candidates) == 1 or top["score"] - candidates[1]["score"] >= 0.1)
	return {"status": "matched" if clear else "unclear", **(top if clear else {}), "candidates": candidates}


@frappe.whitelist()
def match_lines(lines: list | str, supplier: str | None = None, customer: str | None = None) -> dict:
	"""Match free-text order lines (from a photo, an email or typed by the user) to Items.

	Each line is text such as "10 x M8 bolts" or {"text": ..., "qty": ..., "rate": ...}. Tried in order: barcode,
	the supplier's part number (when `supplier` is given), item code, then Desk's item search. A line is "matched"
	when one Item clearly wins, "unclear" with up to 3 candidates to ask the user about, or "no match". Pass
	`supplier` for a purchase (only purchase items) or `customer` for a sale (only sales items).
	"""
	parsed = _parse(lines, [])
	if isinstance(parsed, str):
		parsed = [p for p in parsed.splitlines() if p.strip()]
	purpose = "buy" if supplier else "sell" if customer else None
	out = []
	for i, line in enumerate(parsed[:200], start=1):
		text, qty, extra = _split_line(line)
		if not text:
			continue
		row = {"line": i, "text": text, "qty": qty, **_match_one(text, supplier, purpose)}
		if extra.get("rate") not in (None, ""):
			row["rate"] = flt(extra["rate"])
		out.append(row)
	counts = defaultdict(int)
	for r in out:
		counts[r["status"]] += 1
	return _capped(out, summary=dict(counts))


DIGITS = re.compile(r"\D")


@frappe.whitelist()
def match_party(text: str, party_type: str) -> dict:
	"""Find the Customer or Supplier a piece of text names: a tax id, an email or phone number of one of its
	Contacts, or its name. Returns "matched" with the party, or "unclear" / "no match" with up to 3 candidates.

	`party_type` is "Customer" or "Supplier".
	"""
	if party_type not in ("Customer", "Supplier"):
		frappe.throw(_("party_type must be Customer or Supplier"))
	text = (text or "").strip()
	if not text:
		frappe.throw(_("Give the text to match"))
	name_field = "customer_name" if party_type == "Customer" else "supplier_name"
	found: list[tuple[str, float, str]] = []

	found += [(n, 1.0, "tax id") for n in frappe.get_list(party_type, filters={"tax_id": text}, pluck="name")]
	contacts: list[str] = []
	if "@" in text:
		contacts = frappe.get_list("Contact", filters=[["Contact Email", "email_id", "=", text]], pluck="name")
	elif len(DIGITS.sub("", text)) >= 7:
		tail = DIGITS.sub("", text)[-9:]
		contacts = frappe.get_list("Contact", filters=[["Contact Phone", "phone", "like", f"%{tail}"]], pluck="name")
	if contacts:
		links = frappe.get_list(
			"Contact",
			filters=[["name", "in", contacts], ["Dynamic Link", "link_doctype", "=", party_type]],
			fields=["`tabDynamic Link`.link_name as party"],
		)
		found += [(r.party, 0.95, "contact") for r in links]
	if not found:
		found += [(n, 0.9, "name") for n in frappe.get_list(party_type, filters={name_field: text}, pluck="name")]
	if not found:
		for r in _search(party_type, text, limit=5):
			name = r.get("name") or r.get("value")
			label = r.get(name_field) or r.get("description") or name
			found.append((name, round(max(_similarity(text, str(label)), _similarity(text, str(name))) * 0.85, 2), "search"))

	names = {f[0] for f in found}
	readable = {
		r.name: r
		for r in frappe.get_list(party_type, filters={"name": ["in", list(names)], "disabled": 0}, fields=["name", name_field])
	} if names else {}
	best: dict[str, tuple[float, str]] = {}
	for name, score, how in found:
		if name in readable and score > best.get(name, (-1, ""))[0]:
			best[name] = (score, how)
	candidates = [
		{"party": n, "name": readable[n].get(name_field), "score": s, "matched_by": how}
		for n, (s, how) in sorted(best.items(), key=lambda kv: -kv[1][0])[:3]
	]
	if not candidates:
		return {"status": "no match", "party_type": party_type, "candidates": []}
	top = candidates[0]
	clear = top["score"] >= 0.75 and (len(candidates) == 1 or top["score"] - candidates[1]["score"] >= 0.1)
	return {"status": "matched" if clear else "unclear", "party_type": party_type, **(top if clear else {}), "candidates": candidates}


# ── prices and stock ────────────────────────────────────────────────────────────────────────────────────────────
def _item_rows(items) -> list[dict]:
	parsed = _parse(items, [])
	if isinstance(parsed, str):
		parsed = [parsed]
	rows = []
	for it in parsed:
		row = {"item_code": it} if isinstance(it, str) else dict(it)
		if not row.get("item_code"):
			frappe.throw(_("Every item needs an item_code (use match_lines first)"))
		rows.append(row)
	if not rows:
		frappe.throw(_("Give at least one item"))
	return rows


def _stock(item_codes: list[str], warehouse: str | None = None) -> dict[str, dict]:
	filters = {"item_code": ["in", item_codes]}
	if warehouse:
		filters["warehouse"] = warehouse
	out: dict[str, dict] = defaultdict(lambda: {"actual_qty": 0.0, "projected_qty": 0.0})
	for b in frappe.get_list("Bin", filters=filters, fields=["item_code", "actual_qty", "projected_qty"]):
		out[b.item_code]["actual_qty"] += flt(b.actual_qty)
		out[b.item_code]["projected_qty"] += flt(b.projected_qty)
	return out


@frappe.whitelist()
def price_and_stock(
	items: list | str,
	customer: str | None = None,
	supplier: str | None = None,
	company: str | None = None,
	warehouse: str | None = None,
) -> dict:
	"""Price, UOM and stock for Items, as ERPNext would fill them on an order (price list, pricing rules).

	`items` is a list of item codes or {"item_code", "qty", "uom"}. With `supplier` the buying price is used,
	otherwise the selling price (for `customer` when given). Stock is summed over all warehouses unless `warehouse`
	is given: actual_qty is on hand, projected_qty adds what is ordered and subtracts what is reserved.
	"""
	from erpnext.stock.get_item_details import get_item_details

	rows = _item_rows(items)
	company = _company(company)
	currency = frappe.get_cached_value("Company", company, "default_currency")
	buying = bool(supplier)
	if buying:
		price_list = frappe.db.get_value("Supplier", supplier, "default_price_list") or frappe.db.get_single_value("Buying Settings", "buying_price_list")
	else:
		price_list = (customer and frappe.db.get_value("Customer", customer, "default_price_list")) or frappe.db.get_single_value("Selling Settings", "selling_price_list")
	stock = _stock([r["item_code"] for r in rows], warehouse)
	out = []
	for r in rows:
		ctx = {
			"item_code": r["item_code"],
			"qty": flt(r.get("qty")) or 1,
			"uom": r.get("uom"),
			"company": company,
			"currency": currency,
			"conversion_rate": 1,
			"price_list": price_list,
			"price_list_currency": currency,
			"plc_conversion_rate": 1,
			"doctype": "Purchase Order" if buying else "Sales Order",
			"transaction_date": nowdate(),
			"customer": customer,
			"supplier": supplier,
			"warehouse": warehouse,
		}
		details = get_item_details(frappe._dict(ctx))
		out.append(
			{
				"item_code": r["item_code"],
				"item_name": details.get("item_name"),
				"qty": ctx["qty"],
				"uom": details.get("uom"),
				"stock_uom": details.get("stock_uom"),
				"rate": flt(details.get("rate") or details.get("price_list_rate")),
				"price_list_rate": flt(details.get("price_list_rate")),
				"discount_percentage": flt(details.get("discount_percentage")),
				"pricing_rules": details.get("pricing_rules") or None,
				**stock.get(r["item_code"], {"actual_qty": 0.0, "projected_qty": 0.0}),
			}
		)
	return _capped(out, company=company, currency=currency, price_list=price_list, warehouse=warehouse)


# ── drafts ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _draft(doctype: str, values: dict, items, item_defaults: dict) -> dict:
	# say "not permitted" before looking anything up (insert would check too, after the lookups)
	frappe.has_permission(doctype, "create", throw=True)
	doc = frappe.new_doc(doctype)
	doc.update({k: v for k, v in values.items() if v not in (None, "")})
	for r in _item_rows(items):
		row = {"item_code": r["item_code"], "qty": flt(r.get("qty")) or 1, **item_defaults}
		for key in ("uom", "rate", "warehouse", "description", "schedule_date", "delivery_date"):
			if r.get(key) not in (None, ""):
				row[key] = r[key]
		doc.append("items", row)
	# what a person picking the items in the form gets: price list rates, UOMs, item names
	priced = doc.meta.has_field("currency")
	if priced and hasattr(doc, "set_missing_values"):
		doc.set_missing_values()
	if priced and hasattr(doc, "calculate_taxes_and_totals"):
		doc.calculate_taxes_and_totals()
	doc.insert()
	no_rate = [i.item_code for i in doc.items if priced and not flt(i.get("rate"))]
	return {
		"doctype": doctype,
		"name": doc.name,
		"status": "Draft",
		"crema_url": doc_url(doctype, doc.name),
		"currency": doc.get("currency"),
		"grand_total": doc.get("grand_total"),
		"items": [
			{"item_code": i.item_code, "item_name": i.get("item_name"), "qty": i.qty, "uom": i.get("uom"), "rate": i.get("rate"), "amount": i.get("amount")}
			for i in doc.items
		],
		"note": _("Saved as a draft. Review and submit it in Crema."),
		**({"without_rate": no_rate, "warning": _("No price for {0}: set the rate in Crema.").format(", ".join(no_rate))} if no_rate else {}),
	}


def _date(value, default_days: int = 0) -> str:
	return str(getdate(value)) if value else add_days(nowdate(), default_days)


@frappe.whitelist(methods=["POST"])
def draft_purchase_order(
	supplier: str, items: list | str, company: str | None = None, schedule_date: str | None = None, warehouse: str | None = None
) -> dict:
	"""Save a Purchase Order as a draft (never submitted) for `supplier` with `items` [{"item_code", "qty", "rate"?,
	"uom"?}]. Rates left out come from the buying price list. Returns the draft and its link in Crema."""
	return _draft(
		"Purchase Order",
		{"supplier": supplier, "company": _company(company), "transaction_date": nowdate(), "schedule_date": _date(schedule_date, 7), "set_warehouse": warehouse},
		items,
		{"schedule_date": _date(schedule_date, 7), "warehouse": warehouse},
	)


@frappe.whitelist(methods=["POST"])
def draft_purchase_invoice(
	supplier: str, items: list | str, company: str | None = None, bill_no: str | None = None, bill_date: str | None = None
) -> dict:
	"""Save a Purchase Invoice as a draft (never submitted) for `supplier`'s bill (`bill_no`, `bill_date`) with
	`items` [{"item_code", "qty", "rate"?}]. Returns the draft and its link in Crema."""
	return _draft(
		"Purchase Invoice",
		{"supplier": supplier, "company": _company(company), "posting_date": nowdate(), "bill_no": bill_no, "bill_date": bill_date and _date(bill_date)},
		items,
		{},
	)


@frappe.whitelist(methods=["POST"])
def draft_material_request(
	items: list | str,
	material_request_type: str = "Purchase",
	company: str | None = None,
	schedule_date: str | None = None,
	warehouse: str | None = None,
) -> dict:
	"""Save a Material Request as a draft (never submitted): `items` [{"item_code", "qty", "warehouse"?}] needed by
	`schedule_date`. `material_request_type` is Purchase, Material Transfer, Material Issue, Manufacture or
	Customer Provided. Returns the draft and its link in Crema."""
	return _draft(
		"Material Request",
		{"material_request_type": material_request_type, "company": _company(company), "transaction_date": nowdate(), "schedule_date": _date(schedule_date, 7), "set_warehouse": warehouse},
		items,
		{"schedule_date": _date(schedule_date, 7), "warehouse": warehouse},
	)


@frappe.whitelist(methods=["POST"])
def draft_sales_order(
	customer: str, items: list | str, company: str | None = None, delivery_date: str | None = None, warehouse: str | None = None
) -> dict:
	"""Save a Sales Order as a draft (never submitted) for `customer` with `items` [{"item_code", "qty", "rate"?}],
	delivered by `delivery_date`. Rates left out come from the customer's price list and pricing rules. Returns the
	draft and its link in Crema."""
	return _draft(
		"Sales Order",
		{"customer": customer, "company": _company(company), "transaction_date": nowdate(), "delivery_date": _date(delivery_date, 7), "set_warehouse": warehouse},
		items,
		{"delivery_date": _date(delivery_date, 7), "warehouse": warehouse},
	)


@frappe.whitelist(methods=["POST"])
def draft_quotation(customer: str, items: list | str, company: str | None = None, valid_till: str | None = None) -> dict:
	"""Save a Quotation as a draft (never submitted) for `customer` with `items` [{"item_code", "qty", "rate"?}],
	valid until `valid_till`. Returns the draft and its link in Crema."""
	return _draft(
		"Quotation",
		{"quotation_to": "Customer", "party_name": customer, "company": _company(company), "transaction_date": nowdate(), "valid_till": _date(valid_till, 30)},
		items,
		{},
	)


# ── analysis ────────────────────────────────────────────────────────────────────────────────────────────────────
def _daily_outflow(item_codes: list[str], warehouse: str | None, since: str) -> dict[str, dict[str, float]]:
	"""{item: {date: qty out}} from the stock ledger (sales, issues, consumption)"""
	filters = [["item_code", "in", item_codes], ["posting_date", ">=", since], ["actual_qty", "<", 0], ["is_cancelled", "=", 0]]
	if warehouse:
		filters.append(["warehouse", "=", warehouse])
	out: dict[str, dict[str, float]] = defaultdict(dict)
	rows = frappe.get_list(
		"Stock Ledger Entry",
		filters=filters,
		fields=["item_code", "posting_date", {"SUM": "actual_qty", "as": "qty"}],
		group_by="item_code, posting_date",
		limit_page_length=0,
	)
	for r in rows:
		out[r.item_code][str(r.posting_date)] = -flt(r.qty)
	return out


def _lead_times(item_codes: list[str]) -> dict[str, float]:
	"""median days from Purchase Order to Purchase Receipt, per item (last 12 months)"""
	receipts = frappe.get_list(
		"Purchase Receipt",
		filters=[["docstatus", "=", 1], ["posting_date", ">=", add_months(nowdate(), -12)], ["Purchase Receipt Item", "item_code", "in", item_codes]],
		fields=["posting_date", "`tabPurchase Receipt Item`.item_code as item_code", "`tabPurchase Receipt Item`.purchase_order as po"],
		limit_page_length=0,
	)
	pos = {r.po for r in receipts if r.po}
	po_dates = dict(frappe.get_list("Purchase Order", filters={"name": ["in", list(pos)]}, fields=["name", "transaction_date"], as_list=True)) if pos else {}
	days: dict[str, list[int]] = defaultdict(list)
	for r in receipts:
		if r.po in po_dates:
			days[r.item_code].append(max(0, date_diff(r.posting_date, po_dates[r.po])))
	return {item: statistics.median(d) for item, d in days.items() if d}


@frappe.whitelist()
def reorder_suggestions(warehouse: str | None = None, item_group: str | None = None, days: int = 7) -> dict:
	"""What to buy now: stock items whose projected stock won't last until a new order arrives.

	Per item: projected_qty (on hand + ordered − reserved), the reorder level and qty set on the Item, average daily
	outflow over 30 and 90 days, lead time (Item lead_time_days, else the median days from Purchase Order to
	Purchase Receipt), days_of_cover, and suggested_qty to cover lead time plus `days` more. Most urgent first.
	Optionally only one `warehouse` or `item_group`.
	"""
	days = max(cint(days), 0)
	filters = {"is_stock_item": 1, "disabled": 0}
	if item_group:
		filters["item_group"] = item_group
	items = {i.name: i for i in frappe.get_list("Item", filters=filters, fields=["name", "item_name", "stock_uom", "lead_time_days"], limit_page_length=0)}
	if not items:
		return _capped([], days=days)
	codes = list(items)
	stock = _stock(codes, warehouse)

	reorder: dict[str, dict] = defaultdict(lambda: {"level": 0.0, "qty": 0.0})
	rfilters = [["name", "in", codes]]
	if warehouse:
		rfilters.append(["Item Reorder", "warehouse", "=", warehouse])
	for r in frappe.get_list(
		"Item",
		filters=rfilters,
		fields=["name", "`tabItem Reorder`.warehouse_reorder_level as level", "`tabItem Reorder`.warehouse_reorder_qty as qty"],
		limit_page_length=0,
	):
		reorder[r.name]["level"] += flt(r.level)
		reorder[r.name]["qty"] += flt(r.qty)

	outflow = _daily_outflow(codes, warehouse, add_days(nowdate(), -90))
	lead = _lead_times(codes)
	since30 = add_days(nowdate(), -30)
	rows = []
	for code, item in items.items():
		out = outflow.get(code, {})
		avg90 = sum(out.values()) / 90
		avg30 = sum(q for d, q in out.items() if d >= since30) / 30
		daily = avg30 or avg90
		projected = stock.get(code, {}).get("projected_qty", 0.0)
		level, rqty = reorder[code]["level"], reorder[code]["qty"]
		lead_days = flt(item.lead_time_days) or lead.get(code) or 0
		cover = max(round(projected / daily, 1), 0) if daily else None
		horizon = lead_days + days
		need = daily * horizon - projected
		below_level = level and projected <= level
		runs_out = daily and cover is not None and cover < horizon
		if not (below_level or runs_out):
			continue
		suggested = max(ceil(max(need, 0)), rqty if below_level else 0)
		if level and projected + suggested < level:
			suggested = ceil(level - projected + rqty)
		if suggested <= 0:
			continue
		reasons = []
		if below_level:
			reasons.append(_("at or below its reorder level {0}").format(level))
		if runs_out:
			reasons.append(_("{0} days of cover, {1} needed").format(cover, horizon))
		rows.append(
			{
				"item_code": code,
				"item_name": item.item_name,
				"uom": item.stock_uom,
				"projected_qty": projected,
				"actual_qty": stock.get(code, {}).get("actual_qty", 0.0),
				"reorder_level": level,
				"reorder_qty": rqty,
				"avg_daily_30": round(avg30, 2),
				"avg_daily_90": round(avg90, 2),
				"lead_time_days": lead_days,
				"days_of_cover": cover,
				"suggested_qty": suggested,
				"reason": "; ".join(reasons),
			}
		)
	rows.sort(key=lambda r: (r["days_of_cover"] if r["days_of_cover"] is not None else -1))
	return _capped(rows, days=days, warehouse=warehouse, item_group=item_group)


def _month(d) -> str:
	return str(getdate(d))[:7]


@frappe.whitelist()
def item_sales_trend(item: str, months: int = 12) -> dict:
	"""Monthly sales of one Item (submitted Sales Invoices, returns included as negatives): qty and amount in the
	company currency for each of the last `months` months, next to the same month a year earlier."""
	months = min(max(cint(months), 1), 36)
	start = get_first_day(add_months(nowdate(), -(months - 1)))
	since = add_months(start, -12)
	rows = frappe.get_list(
		"Sales Invoice",
		filters=[["docstatus", "=", 1], ["posting_date", ">=", since], ["Sales Invoice Item", "item_code", "=", item]],
		fields=[
			"posting_date",
			{"SUM": "`tabSales Invoice Item`.stock_qty", "as": "qty"},
			{"SUM": "`tabSales Invoice Item`.base_net_amount", "as": "amount"},
		],
		group_by="posting_date",
		limit_page_length=0,
	)
	qty: dict[str, float] = defaultdict(float)
	amount: dict[str, float] = defaultdict(float)
	for r in rows:
		qty[_month(r.posting_date)] += flt(r.qty)
		amount[_month(r.posting_date)] += flt(r.amount)
	out = []
	for i in range(months):
		m = _month(add_months(start, i))
		ly = _month(add_months(start, i - 12))
		change = round((amount[m] - amount[ly]) / amount[ly] * 100, 1) if amount[ly] else None
		out.append({"month": m, "qty": qty[m], "amount": round(amount[m], 2), "last_year_qty": qty[ly], "last_year_amount": round(amount[ly], 2), "change_pct": change})
	total = sum(r["amount"] for r in out)
	total_ly = sum(r["last_year_amount"] for r in out)
	return _capped(
		out,
		item=item,
		total_qty=sum(r["qty"] for r in out),
		total_amount=round(total, 2),
		last_year_amount=round(total_ly, 2),
		change_pct=round((total - total_ly) / total_ly * 100, 1) if total_ly else None,
	)


@frappe.whitelist()
def customer_slowdown(months: int = 3) -> dict:
	"""Customers buying less: net sales in the last `months` months against the `months` before, and days since
	their last invoice against their usual gap between invoices (last 12 months). Flagged when sales dropped more
	than 30 % or the last order is more than 1.5 times their usual gap ago. Biggest drop first."""
	months = min(max(cint(months), 1), 12)
	today = nowdate()
	recent_from = add_months(today, -months)
	before_from = add_months(today, -2 * months)
	history_from = min(getdate(before_from), getdate(add_months(today, -12)))
	rows = frappe.get_list(
		"Sales Invoice",
		filters=[["docstatus", "=", 1], ["posting_date", ">=", history_from]],
		fields=["customer", "customer_name", "posting_date", {"SUM": "base_net_total", "as": "amount"}],
		group_by="customer, customer_name, posting_date",
		limit_page_length=0,
	)
	per: dict[str, dict] = {}
	for r in rows:
		c = per.setdefault(r.customer, {"name": r.customer_name, "recent": 0.0, "before": 0.0, "dates": set()})
		d = getdate(r.posting_date)
		if d >= getdate(recent_from):
			c["recent"] += flt(r.amount)
		elif d >= getdate(before_from):
			c["before"] += flt(r.amount)
		if flt(r.amount) > 0:
			c["dates"].add(d)
	out = []
	for customer, c in per.items():
		dates = sorted(c["dates"])
		if not dates:
			continue
		gaps = [(b - a).days for a, b in zip(dates, dates[1:])]
		usual = statistics.median(gaps) if gaps else None
		since_last = date_diff(today, dates[-1])
		drop = round((c["before"] - c["recent"]) / c["before"] * 100, 1) if c["before"] > 0 else None
		late = bool(usual and since_last > 1.5 * usual)
		if not ((drop is not None and drop > 30) or late):
			continue
		reasons = []
		if drop is not None and drop > 30:
			reasons.append(_("sales down {0}%").format(drop))
		if late:
			reasons.append(_("{0} days since the last invoice, usually {1}").format(since_last, usual))
		out.append(
			{
				"customer": customer,
				"customer_name": c["name"],
				"recent_amount": round(c["recent"], 2),
				"previous_amount": round(c["before"], 2),
				"drop_pct": drop,
				"last_invoice": str(dates[-1]),
				"days_since_last": since_last,
				"usual_gap_days": usual,
				"reason": "; ".join(reasons),
			}
		)
	out.sort(key=lambda r: -(r["drop_pct"] if r["drop_pct"] is not None else 0))
	return _capped(out, months=months, currency=frappe.get_cached_value("Company", _company(), "default_currency"))


# ── reports ─────────────────────────────────────────────────────────────────────────────────────────────────────
def _column(col) -> dict:
	if isinstance(col, dict):
		return {"fieldname": col.get("fieldname") or frappe.scrub(col.get("label") or ""), "label": col.get("label"), "fieldtype": col.get("fieldtype")}
	# "Label:Fieldtype/Options:Width"
	parts = str(col).split(":")
	return {"fieldname": frappe.scrub(parts[0]), "label": parts[0], "fieldtype": (parts[1].split("/")[0] if len(parts) > 1 else "Data") or "Data"}


@frappe.whitelist()
def run_report(name: str, filters: dict | str | None = None) -> dict:
	"""Run a report the user may run (Report Builder, Query or Script report) with `filters`, e.g.
	{"company": "...", "from_date": "2026-01-01", "to_date": "2026-03-31"}. Returns its columns and up to 50 rows
	as {fieldname: value}, plus how many rows there were. Use get_document("Report", name) to see its filters."""
	from frappe.desk.query_report import run

	result = run(name, filters=_parse(filters, {}) or {}, ignore_prepared_report=True)
	columns = [_column(c) for c in result.get("columns") or []]
	rows = []
	for row in result.get("result") or []:
		if isinstance(row, dict):
			rows.append({c["fieldname"]: row.get(c["fieldname"]) for c in columns})
		elif isinstance(row, list | tuple):
			rows.append({c["fieldname"]: v for c, v in zip(columns, row)})
	return _capped(rows, report=name, columns=columns, message=result.get("message"))
