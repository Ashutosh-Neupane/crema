// Crema and Frappe on one server (crema-desk deploy/nginx/crema.conf): Crema owns /desk, so nginx serves Frappe's own
// Desk pages (POS, setup wizard, builders, any app page Crema doesn't draw) at /app/<route> from Frappe's /desk/<route>.
// This script runs in Desk before its router starts (app_include_js comes before $(document).ready):
//   1. it gives the page the /desk/<route> address Desk's router needs, without a reload;
//   2. after that, any Form, List, Report, Tree or Workspace the user goes to is loaded in full, so nginx hands it to
//      Crema; only Desk's own pages stay in Desk.
// It does nothing in a Desk reached at /desk (Frappe on its own, no Crema in front) or inside Crema's dev-mode frame,
// which brings its own bridge.
(function () {
	var path = window.location.pathname;
	if (window.parent !== window) return;
	if (path !== "/app" && path.indexOf("/app/") !== 0) return;

	window.history.replaceState(
		window.history.state,
		"",
		"/desk" + path.slice(4) + window.location.search + window.location.hash
	);
	window.crema_hosted = true;

	// the screens Crema draws (crema-desk lib/navigation/deskRoute.ts); a Desk page's route[0] is its own name
	var CREMA_KINDS = ["Form", "List", "Tree", "query-report", "Workspaces", "Report", "dashboard-view", "print"];

	var hook = function () {
		if (!window.frappe || !frappe.router || !frappe.router.on) return setTimeout(hook, 100);
		frappe.router.on("change", function () {
			var route = frappe.get_route ? frappe.get_route() : [];
			if (route && CREMA_KINDS.indexOf(route[0]) !== -1) {
				// Desk has already put /desk/<that screen> in the address bar: load it, and nginx serves Crema
				window.location.replace(window.location.href);
			}
		});
	};
	hook();
})();
