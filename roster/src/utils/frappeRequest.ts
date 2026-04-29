function normalizeUrl(url: string) {
	if (!url) {
		throw new Error("[frappeRequest] options.url is required");
	}

	if (!url.startsWith("/") && !url.startsWith("http")) {
		return "/api/method/" + url;
	}

	return url;
}

function cleanSiteName(siteName: unknown) {
	return String(siteName || "").trim();
}

function getSiteName() {
	const configuredSite = cleanSiteName(import.meta.env.VITE_SITE_NAME);
	if (configuredSite) return configuredSite;

	const params = new URLSearchParams(window.location.search);
	const explicitSiteName = cleanSiteName(
		params.get("site") || params.get("tenant") || params.get("site_name"),
	);
	if (explicitSiteName) return explicitSiteName;

	const hostname = cleanSiteName(window.location.hostname);
	if (!hostname || hostname === "localhost" || hostname === "127.0.0.1") {
		return "hrms.localhost";
	}

	return hostname;
}

function appendParams(url: string, params: Record<string, unknown>) {
	const parsedUrl = new URL(url, window.location.origin);
	Object.entries(params || {}).forEach(([key, value]) => {
		if (value !== undefined && value !== null) {
			parsedUrl.searchParams.append(key, String(value));
		}
	});

	return url.startsWith("http")
		? parsedUrl.toString()
		: parsedUrl.pathname + parsedUrl.search;
}

async function readJson(response: Response) {
	const text = await response.text();
	if (!text) return {};

	try {
		return JSON.parse(text);
	} catch {
		return { message: text };
	}
}

function normalizeMessages(messages: unknown[]) {
	return messages
		.flat()
		.map((message: any) => {
			if (!message) return null;
			if (typeof message !== "string") return message.message || String(message);

			try {
				return JSON.parse(message).message;
			} catch {
				return message;
			}
		})
		.filter(Boolean);
}

function parseServerMessages(serverMessages: unknown) {
	if (!serverMessages) return [];

	try {
		return JSON.parse(String(serverMessages));
	} catch {
		return [String(serverMessages)];
	}
}

function buildRequestError(url: string, response: Response, data: any) {
	const errorData = data || {};
	const messages = normalizeMessages([
		parseServerMessages(errorData._server_messages),
		errorData.message,
	]);

	if (!messages.length) {
		messages.push(
			errorData._error_message ||
				errorData.exception ||
				`Request to ${url} failed with ${response.status} ${
					response.statusText || "Error"
				} and no response body` ||
				"Unable to reach the Frappe server",
		);
	}

	const error: any = new Error(
		[url, errorData.exc_type, errorData._error_message || messages[0]]
			.filter(Boolean)
			.join(" "),
	);
	error.exc_type = errorData.exc_type;
	error.exc = errorData.exc;
	error.response = response;
	error.status = response.status;
	error.messages = messages;

	return error;
}

export async function frappeRequest(options: any = {}) {
	const method = (options.method || "POST").toUpperCase();
	const url = normalizeUrl(options.url);
	const fetchUrl = method === "GET" ? appendParams(url, options.params) : url;
	const body =
		method === "GET" || !options.params
			? undefined
			: JSON.stringify(options.params);

	try {
		const response = await fetch(fetchUrl, {
			method,
			headers: {
				Accept: "application/json",
				"Content-Type": "application/json; charset=utf-8",
				"X-Frappe-Site-Name": getSiteName(),
				...(options.headers || {}),
			},
			body,
		});
		const data: any = await readJson(response);

		if (response.ok) {
			if (data.docs || url === "/api/method/login") {
				return data;
			}
			return data.message;
		}

		throw buildRequestError(url, response, data);
	} catch (error: any) {
		if (!error.messages) {
			error.messages = [error.message || "Unable to reach the Frappe server"];
		}
		throw error;
	}
}
