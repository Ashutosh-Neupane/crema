app_name = "crema"
app_title = "Crema"
app_publisher = "Ashutosh Neupane"
app_description = "Crema: the desk home, AI tools and Connect Claude for Frappe sites"
app_email = "ashutoshneupane495@gmail.com"
app_license = "mit"

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "crema",
# 		"logo": "/assets/crema/logo.png",
# 		"title": "Crema",
# 		"route": "/crema",
# 		"has_permission": "crema.api.permission.has_app_permission",
# 	}
# ]

# The dock, the rail down the left of the desk, is a document rather than a hook. Author it in
# Manage Dock on a developer-mode site and press Export to App, and it is written to
# `crema/dock/crema/crema.json` for git to carry. An app that ships none has no
# rail: its sidebar gets a switcher in the header instead.
#
# A companion app, one that extends a host app rather than standing on its own, says so with
# `mount_on` on that same record, and its entries are appended to the host's rail. Mounting keeps
# the companion off the apps screen, so it takes precedence over any add_to_apps_screen above.

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/crema/css/crema.css"
# app_include_js = "/assets/crema/js/crema.js"
# Crema in front of Frappe on one server: Desk pages served at /app hand Forms, Lists and Reports back to Crema
app_include_js = ["/assets/crema/js/crema_desk.js"]

# include js, css files in header of web template
# web_include_css = "/assets/crema/css/crema.css"
# web_include_js = "/assets/crema/js/crema.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "crema/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_kanban_js = {"doctype" : "public/js/doctype_kanban.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "crema/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "crema.utils.jinja_methods",
# 	"filters": "crema.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "crema.install.before_install"
# after_install = "crema.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "crema.uninstall.before_uninstall"
# after_uninstall = "crema.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "crema.utils.before_app_install"
# after_app_install = "crema.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "crema.utils.before_app_uninstall"
# after_app_uninstall = "crema.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "crema.build.after_build"

# To hook into the build process of other apps
# The list of apps being built is passed as an argument

# after_app_build = "crema.build.after_app_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "crema.notifications.get_notification_config"

# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"
# awesomebar_search = ["crema.search.awesomebar_results"]

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Document Events
# ---------------
# Hook on document methods and events

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"crema.tasks.all"
# 	],
# 	"daily": [
# 		"crema.tasks.daily"
# 	],
# 	"hourly": [
# 		"crema.tasks.hourly"
# 	],
# 	"weekly": [
# 		"crema.tasks.weekly"
# 	],
# 	"monthly": [
# 		"crema.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "crema.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "crema.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "crema.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "crema.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["crema.utils.before_request"]
# after_request = ["crema.utils.after_request"]

# Job Events
# ----------
# before_job = ["crema.utils.before_job"]
# after_job = ["crema.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"crema.auth.validate"
# ]

# on_social_login = "crema.auth.on_social_login"

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []


# ---------------------------------------------------------------------------------------------------------------
# Crema (docs/PHASE2_DESIGN.md § 5.14 in the crema-desk repo)

after_install = "crema.install.after_install"

doc_events = {
	"*": {
		# drafts only through Claude: refused for MCP requests
		"before_submit": "crema.ai.guard.refuse_final_actions",
		"before_cancel": "crema.ai.guard.refuse_final_actions",
		"on_trash": "crema.ai.guard.refuse_final_actions",
		# "Created / Updated via Claude" on the timeline
		"after_insert": "crema.ai.guard.note_via_claude",
		"on_update": "crema.ai.guard.note_via_claude",
	},
	# ⌘K's open-by-ID map follows naming changes
	"DocType": {"on_update": "crema.api.search.clear_cache"},
	"Property Setter": {
		"on_update": "crema.api.search.clear_cache",
		"on_trash": "crema.api.search.clear_cache",
	},
}

# AI activity: one Crema AI Log row per MCP tool call
before_request = ["crema.ai.activity.before_request", "crema.desk_redirect.before_request"]
after_request = ["crema.ai.activity.after_request", "crema.desk_redirect.after_request"]
