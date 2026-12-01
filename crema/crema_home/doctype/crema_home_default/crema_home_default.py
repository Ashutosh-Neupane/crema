# Copyright (c) 2026, Ashutosh Neupane and contributors
# For license information, please see license.txt

import json

import frappe
from frappe import _
from frappe.model.document import Document


class CremaHomeDefault(Document):
	def validate(self):
		layout = json.loads(self.layout) if isinstance(self.layout, str) else (self.layout or {})
		if not isinstance(layout, dict):
			frappe.throw(_("Layout must be an object with pinned and hidden card ids"))
		clean = {key: [str(x) for x in layout.get(key) or [] if x][:50] for key in ("pinned", "hidden")}
		self.layout = json.dumps(clean)

	def on_update(self):
		from crema.api.home import clear_role_defaults

		clear_role_defaults()

	def on_trash(self):
		from crema.api.home import clear_role_defaults

		clear_role_defaults()
