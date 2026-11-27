import frappe

SETTINGS = "Crema AI Settings"


def after_install():
	"""store Crema AI Settings' field defaults (drafts only, logging on) where no value is stored yet"""
	stored = set(frappe.get_all("Singles", filters={"doctype": SETTINGS}, pluck="field", order_by=None))
	for df in frappe.get_meta(SETTINGS).fields:
		if df.default is not None and df.fieldname not in stored:
			frappe.db.set_single_value(SETTINGS, df.fieldname, df.default)
