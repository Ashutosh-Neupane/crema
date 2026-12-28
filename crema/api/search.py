"""Open a document by its ID from Crema's ⌘K palette.

Frappe's global search ranks full-text matches of a document's content, so typing an ID such as SAL-ORD-2026-00010
finds documents that mention it, not the document itself (the hyphens split it into words). This module maps an ID
to the DocTypes whose naming could have produced it, then returns the ones that exist and that the user may read.

The prefix map comes from each DocType's naming: `naming_series` options (with Property Setter overrides, which is
how sites change their series) and `autoname` patterns such as `PREFIX-.#####` or `format:PREFIX-{####}`. It is
cached per site for an hour; DocType changes clear it through `clear_cache` (hooks: doc_events on DocType and
Property Setter).
"""

import re

import frappe

PREFIX_CACHE_KEY = "crema:search:name_prefixes"
PREFIX_TTL = 60 * 60
MAX_RESULTS = 5
# an ID worth looking up: a letter first, a digit somewhere, no spaces (SAL-ORD-2026-00010, ACC-SINV-2026-00001)
ID_SHAPE = re.compile(r"^[A-Za-z][\w./-]*\d[\w./-]*$")


def _prefix(pattern: str) -> str:
	"""The literal start of a naming pattern: "SAL-ORD-.YYYY.-" → "SAL-ORD-", "format:PO-{YYYY}" → "PO-"."""
	pattern = pattern.strip()
	if pattern.startswith("format:"):
		pattern = pattern[len("format:") :]
		return pattern.split("{", 1)[0]
	return pattern.split(".", 1)[0]


def _prefix_map() -> dict[str, list[str]]:
	"""{prefix: [DocType, …]}, the longest prefixes first when matched."""
	cached = frappe.cache.get_value(PREFIX_CACHE_KEY)
	if cached is not None:
		return cached

	prefixes: dict[str, set[str]] = {}

	def add(doctype: str, pattern: str | None):
		for line in (pattern or "").splitlines():
			p = _prefix(line)
			if len(p) >= 2:
				prefixes.setdefault(p.upper(), set()).add(doctype)

	for row in frappe.get_all(
		"DocField",
		filters={"fieldname": "naming_series", "parenttype": "DocType"},
		fields=["parent", "options"],
	):
		add(row.parent, row.options)
	for row in frappe.get_all(
		"Property Setter",
		filters={"field_name": "naming_series", "property": "options"},
		fields=["doc_type", "value"],
	):
		add(row.doc_type, row.value)
	for row in frappe.get_all(
		"DocType",
		filters={"autoname": ["not in", ["", "hash", "Prompt", "naming_series:", "autoincrement", "UUID"]]},
		fields=["name", "autoname"],
	):
		if row.autoname and not row.autoname.startswith(("field:", "naming_series:")):
			add(row.name, row.autoname)

	result = {p: sorted(dts) for p, dts in prefixes.items()}
	frappe.cache.set_value(PREFIX_CACHE_KEY, result, expires_in_sec=PREFIX_TTL)
	return result


def clear_cache(doc=None, method=None):
	frappe.cache.delete_value(PREFIX_CACHE_KEY)


def candidate_doctypes(name: str) -> list[str]:
	"""DocTypes whose naming could produce `name`, longest matching prefix first."""
	upper = name.upper()
	seen: list[str] = []
	for prefix in sorted(_prefix_map(), key=len, reverse=True):
		if upper.startswith(prefix):
			for dt in _prefix_map()[prefix]:
				if dt not in seen:
					seen.append(dt)
	return seen


@frappe.whitelist()
def find_by_name(name: str) -> list[dict]:
	"""The documents named exactly `name` that the session user may read: [{doctype, name, title}]."""
	name = (name or "").strip()
	if not ID_SHAPE.match(name) or len(name) > 140:
		return []

	readable = set(frappe.get_user().get_can_read())
	found = []
	for doctype in candidate_doctypes(name):
		if doctype not in readable:
			continue
		actual = frappe.db.get_value(doctype, name, "name")  # names compare case-insensitively in MariaDB
		if not actual or not frappe.has_permission(doctype, "read", doc=actual):
			continue
		meta = frappe.get_meta(doctype)
		title = frappe.db.get_value(doctype, actual, meta.title_field) if meta.title_field else None
		found.append({"doctype": doctype, "name": actual, "title": title or actual})
		if len(found) >= MAX_RESULTS:
			break
	return found
