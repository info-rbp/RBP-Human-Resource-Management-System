const SITE_STORAGE_KEY = "rbp_hrms_site_name"

function cleanSiteName(siteName) {
	return (siteName || "").toString().trim()
}

function getStoredSiteName() {
	try {
		return cleanSiteName(window.localStorage?.getItem(SITE_STORAGE_KEY))
	} catch {
		return ""
	}
}

function getLocalDevSiteName() {
	const hostname = cleanSiteName(window.location.hostname)
	if (!hostname || hostname === "localhost" || hostname === "127.0.0.1") {
		return "hrms.localhost"
	}
	return hostname
}

export function setSiteName(siteName) {
	const cleanedSiteName = cleanSiteName(siteName)

	if (typeof window !== "undefined") {
		window.site_name = cleanedSiteName
		try {
			if (cleanedSiteName) {
				window.localStorage?.setItem(SITE_STORAGE_KEY, cleanedSiteName)
			} else {
				window.localStorage?.removeItem(SITE_STORAGE_KEY)
			}
		} catch {
			// localStorage can be unavailable in locked-down browser contexts.
		}
	}

	return cleanedSiteName
}

export function getSiteName() {
	if (import.meta.env.VITE_SITE_NAME) {
		return cleanSiteName(import.meta.env.VITE_SITE_NAME)
	}

	if (typeof window === "undefined") {
		return ""
	}

	if (window?.frappe?.boot?.site_name) {
		return cleanSiteName(window.frappe.boot.site_name)
	}

	const params = new URLSearchParams(window.location.search)
	const explicitSiteName =
		params.get("site") || params.get("tenant") || params.get("site_name")
	if (explicitSiteName) {
		return explicitSiteName
	}

	const pathSegments = window.location.pathname.split("/").filter(Boolean)
	const ignoredSegments = new Set([
		"hrms",
		"login",
		"app",
		"api",
		"assets",
		"files",
		"private",
	])
	if (pathSegments.length && !ignoredSegments.has(pathSegments[0])) {
		return pathSegments[0]
	}

	const storedSiteName = getStoredSiteName()
	if (storedSiteName) {
		return storedSiteName
	}

	if (window.site_name) {
		return cleanSiteName(window.site_name)
	}

	return getLocalDevSiteName()
}

export function getFrappeHeaders() {
	const headers = {
		"X-Frappe-Site-Name": getSiteName(),
		Accept: "application/json",
		"Content-Type": "application/json; charset=utf-8",
	}

	if (typeof window !== "undefined" && window.csrf_token && window.csrf_token !== "{{ csrf_token }}") {
		headers["X-Frappe-CSRF-Token"] = window.csrf_token
	}

	return headers
}

export function getSocketIoPort() {
	return import.meta.env.VITE_SOCKETIO_PORT || 8000
}
