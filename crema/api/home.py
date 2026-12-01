"""What the Crema home learns on the server (docs/PHASE2_DESIGN.md § 4.1.4, § 4.1.8, PR 2c).

Crema ranks the home's cards in the browser (crema-desk lib/home/rank.ts) from what a normal user can read. This
module adds what only the server has:

- the user's usage profile: Route History (screens opened, in Desk or in Crema) and Version (documents edited),
  decayed with a 14-day half-life over 90 days, as one number per DocType and per report;
- the role prior: the share of users with the same roles who used each DocType in the last 30 days, for users who
  are new and have no history of their own (aggregate counts only: no names or records of other users);
- the role default: cards a System Manager pinned or hid for a role (Crema Home Default);
- drafts Claude made for the user that are still drafts ("Drafts from Claude" in Needs you).

Log tables are read only for the session user, or as counts. Usage is cached 10 minutes per user, the prior a day
per role set.
"""

import hashlib
import json
from collections import defaultdict

import frappe
from frappe import _
from frappe.query_builder.functions import Count, Date
from frappe.utils import add_days, cint, date_diff, getdate, now_datetime, nowdate

HALF_LIFE_DAYS = 14
USAGE_DAYS = 90
PRIOR_DAYS = 30
WEIGHT = {"edited": 2, "opened": 1, "visited": 1}
# roles every desk user has: they say nothing about the work someone does
AUTOMATIC_ROLES = {"All", "Guest", "Desk User", "Administrator"}

USAGE_TTL = 10 * 60
PRIOR_TTL = 24 * 60 * 60
DEFAULTS_KEY = "crema:home:role_defaults"


def _usage_key(user: str) -> str:
	return f"crema:home:usage:{user}"


def _decay(age_days: float) -> float:
	return 0.5 ** (max(age_days, 0) / HALF_LIFE_DAYS)


def parse_route(route: str) -> tuple[str, str] | None:
	"""A Desk route string → ("doctype", X) for List/X/…, Tree/X, Form/X/…, or ("report", X) for query-report/X"""
	parts = (route or "").split("/")
	if len(parts) < 2 or not parts[1]:
		return None
	if parts[0] in ("List", "Tree", "Form", "Report", "Kanban", "Calendar", "Gantt", "Dashboard View"):
		return ("doctype", parts[1])
	if parts[0] == "query-report":
		return ("report", parts[1])
	return None


def _readable_doctypes(user: str) -> set[str]:
	from frappe.permissions import get_doctypes_with_read

	return set(get_doctypes_with_read(user))


def _allowed_reports(user: str) -> set[str]:
	from frappe.desk.desk_views import DeskViews

	return DeskViews.get_allowed_report_names(user=user)


def compute_usage(user: str, today=None) -> dict:
	"""{"doctypes": {DocType: score}, "reports": {Report: score}, "events": n}; scores are decayed event weights"""
	today = getdate(today or nowdate())
	since = add_days(today, -USAGE_DAYS)
	doctypes: dict[str, float] = defaultdict(float)
	reports: dict[str, float] = defaultdict(float)
	events = 0

	rh = frappe.qb.DocType("Route History")
	day = Date(rh.creation)
	rows = (
		frappe.qb.from_(rh)
		.select(rh.route, day.as_("day"), Count("*").as_("n"))
		.where((rh.user == user) & (rh.creation >= since))
		.groupby(rh.route, day)
		.run(as_dict=True)
	)
	for r in rows:
		fact = parse_route(r.route)
		if not fact:
			continue
		kind = "opened" if r.route.startswith("Form/") else "visited"
		weight = WEIGHT[kind] * cint(r.n) * _decay(date_diff(today, r.day))
		events += cint(r.n)
		(doctypes if fact[0] == "doctype" else reports)[fact[1]] += weight

	ver = frappe.qb.DocType("Version")
	vday = Date(ver.creation)
	for r in (
		frappe.qb.from_(ver)
		.select(ver.ref_doctype, vday.as_("day"), Count("*").as_("n"))
		.where((ver.owner == user) & (ver.creation >= since))
		.groupby(ver.ref_doctype, vday)
		.run(as_dict=True)
	):
		events += cint(r.n)
		doctypes[r.ref_doctype] += WEIGHT["edited"] * cint(r.n) * _decay(date_diff(today, r.day))

	readable = _readable_doctypes(user)
	allowed = _allowed_reports(user)
	return {
		"doctypes": {k: round(v, 4) for k, v in doctypes.items() if k in readable},
		"reports": {k: round(v, 4) for k, v in reports.items() if k in allowed},
		"events": events,
	}


def usage_profile(user: str) -> dict:
	cached = frappe.cache.get_value(_usage_key(user))
	if cached is not None:
		return cached
	profile = compute_usage(user)
	frappe.cache.set_value(_usage_key(user), profile, expires_in_sec=USAGE_TTL)
	return profile


def role_set(user: str) -> list[str]:
	return sorted(set(frappe.get_roles(user)) - AUTOMATIC_ROLES)


def compute_prior(user: str, today=None) -> dict:
	"""{DocType: share of the other users with exactly this user's roles who used it in the last 30 days}"""
	roles = role_set(user)
	if not roles:
		return {}
	hr = frappe.qb.DocType("Has Role")
	u = frappe.qb.DocType("User")
	rows = (
		frappe.qb.from_(hr)
		.join(u)
		.on(u.name == hr.parent)
		.select(hr.parent, hr.role)
		.where((hr.parenttype == "User") & (u.enabled == 1) & (u.user_type == "System User") & (hr.parent != user))
		.run(as_dict=True)
	)
	sets: dict[str, set[str]] = defaultdict(set)
	for r in rows:
		if r.role not in AUTOMATIC_ROLES:
			sets[r.parent].add(r.role)
	peers = [p for p, s in sets.items() if sorted(s) == roles]
	if not peers:
		return {}
	since = add_days(getdate(today or nowdate()), -PRIOR_DAYS)
	rh = frappe.qb.DocType("Route History")
	users_per_doctype: dict[str, set[str]] = defaultdict(set)
	for r in (
		frappe.qb.from_(rh)
		.select(rh.user, rh.route)
		.distinct()
		.where(rh.user.isin(peers) & (rh.creation >= since))
		.run(as_dict=True)
	):
		fact = parse_route(r.route)
		if fact and fact[0] == "doctype":
			users_per_doctype[fact[1]].add(r.user)
	readable = _readable_doctypes(user)
	return {dt: round(len(us) / len(peers), 4) for dt, us in users_per_doctype.items() if dt in readable}


def role_prior(user: str) -> dict:
	key = f"crema:home:prior:{hashlib.sha1(json.dumps(role_set(user)).encode()).hexdigest()}"
	cached = frappe.cache.get_value(key)
	if cached is None:
		cached = compute_prior(user)
		frappe.cache.set_value(key, cached, expires_in_sec=PRIOR_TTL)
	readable = _readable_doctypes(user)  # the role set is shared; what one user may read isn't always
	return {k: v for k, v in cached.items() if k in readable}


def _all_role_defaults() -> list[dict]:
	cached = frappe.cache.get_value(DEFAULTS_KEY)
	if cached is None:
		cached = frappe.get_all("Crema Home Default", fields=["role", "priority", "layout"], order_by="priority desc, modified desc")
		frappe.cache.set_value(DEFAULTS_KEY, cached)
	return cached


def clear_role_defaults():
	frappe.cache.delete_value(DEFAULTS_KEY)


def role_default(user: str) -> dict | None:
	"""the highest-priority Crema Home Default among the user's roles: {"role", "pinned", "hidden"}"""
	roles = set(frappe.get_roles(user))
	for d in _all_role_defaults():
		if d["role"] in roles:
			layout = json.loads(d["layout"]) if isinstance(d["layout"], str) else (d["layout"] or {})
			return {"role": d["role"], "pinned": layout.get("pinned") or [], "hidden": layout.get("hidden") or []}
	return None


def claude_drafts(user: str, days: int = 30, limit: int = 10) -> list[dict]:
	"""documents Claude created for this user in the last `days` days that are still drafts and still readable"""
	logs = frappe.get_all(
		"Crema AI Log",
		filters={
			"user": user,
			"via_claude": 1,
			"result": "Success",
			"reference_name": ["is", "set"],
			"creation": [">=", add_days(now_datetime(), -days)],
		},
		fields=["reference_doctype", "reference_name", "creation", "tool", "method"],
		order_by="creation desc",
		limit=200,
	)
	out, seen = [], set()
	for log in logs:
		key = (log.reference_doctype, log.reference_name)
		# only what made a document: create_document, or a crema.ai.tools.draft_* through call_method
		if not (log.tool == "create_document" or (log.method or "").startswith("crema.ai.tools.draft_")):
			continue
		if key in seen or not log.reference_doctype:
			continue
		seen.add(key)
		meta = frappe.get_meta(log.reference_doctype)
		fields = ["name", "docstatus", "modified"] + ([meta.title_field] if meta.title_field and meta.title_field != "name" else [])
		doc = frappe.db.get_value(log.reference_doctype, log.reference_name, fields, as_dict=True)
		# only submittable drafts wait for the user (a ToDo or a Note is done once made)
		if not doc or not meta.is_submittable or doc.docstatus != 0:
			continue
		if not frappe.has_permission(log.reference_doctype, "read", doc.name, user=user):
			continue
		out.append(
			{
				"doctype": log.reference_doctype,
				"name": doc.name,
				"title": (doc.get(meta.title_field) if meta.title_field else None) or doc.name,
				"created": str(log.creation),
			}
		)
		if len(out) >= limit:
			break
	return out


@frappe.whitelist()
def get_profile() -> dict:
	"""Everything the Crema home learns about the session user, in one call."""
	user = frappe.session.user
	if user == "Guest":
		frappe.throw(_("Sign in first"), frappe.PermissionError)
	return {
		"usage": usage_profile(user),
		"prior": role_prior(user),
		"role_default": role_default(user),
		"claude_drafts": claude_drafts(user),
		"can_publish": "System Manager" in frappe.get_roles(user),
		"roles": role_set(user),
	}


@frappe.whitelist(methods=["POST"])
def publish_role_default(role: str, layout: dict | str, priority: int | None = None) -> dict:
	"""System Manager: make `layout` ({"pinned": [...], "hidden": [...]}) the home default for everyone with `role`."""
	frappe.only_for("System Manager")
	if not frappe.db.exists("Role", role):
		frappe.throw(_("No role {0}").format(role))
	layout = json.loads(layout) if isinstance(layout, str) else layout
	if frappe.db.exists("Crema Home Default", role):
		doc = frappe.get_doc("Crema Home Default", role)
	else:
		doc = frappe.new_doc("Crema Home Default")
		doc.role = role
	doc.layout = json.dumps(layout)
	if priority is not None:
		doc.priority = cint(priority)
	doc.published_by = frappe.session.user
	doc.save()
	return {"role": doc.role, "priority": doc.priority, "layout": json.loads(doc.layout)}


@frappe.whitelist(methods=["POST"])
def remove_role_default(role: str) -> None:
	frappe.only_for("System Manager")
	if frappe.db.exists("Crema Home Default", role):
		frappe.delete_doc("Crema Home Default", role)
