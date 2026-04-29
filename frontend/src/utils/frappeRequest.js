import { getFrappeHeaders } from "@/utils/siteName"

function normalizeMethod(method) {
	return (method || "POST").toUpperCase()
}

function normalizeUrl(url) {
	if (!url) {
		throw new Error("[frappeRequest] options.url is required")
	}

	if (!url.startsWith("/") && !url.startsWith("http")) {
		return "/api/method/" + url
	}

	return url
}

function appendParams(url, params) {
	if (!params) return url

	const parsedUrl = new URL(url, window.location.origin)
	Object.entries(params).forEach(([key, value]) => {
		if (value !== undefined && value !== null) {
			parsedUrl.searchParams.append(key, value)
		}
	})

	return url.startsWith("http") ? parsedUrl.toString() : parsedUrl.pathname + parsedUrl.search
}

async function readResponseText(response) {
	try {
		return await response.text()
	} catch {
		return ""
	}
}

async function readResponseJson(response) {
	const text = await readResponseText(response)
	if (!text) return {}

	try {
		return JSON.parse(text)
	} catch {
		return { message: text }
	}
}

function parseServerMessages(serverMessages) {
	if (!serverMessages) return []

	try {
		return JSON.parse(serverMessages)
	} catch {
		return [serverMessages]
	}
}

function normalizeMessages(messages) {
	return messages
		.flat()
		.map((message) => {
			if (!message) return null
			if (typeof message !== "string") return message.message || String(message)

			try {
				return JSON.parse(message).message
			} catch {
				return message
			}
		})
		.filter(Boolean)
}

function buildRequestError({ url, response, data }) {
	const errorData = data || {}
	const messages = normalizeMessages([
		parseServerMessages(errorData._server_messages),
		errorData.message,
	])

	if (!messages.length) {
		messages.push(
			errorData._error_message ||
				errorData.exception ||
				(response
					? `Request to ${url} failed with ${response.status} ${response.statusText || "Error"} and no response body`
					: null) ||
				"Unable to reach the Frappe server",
		)
	}

	let exception = errorData.exc
	if (exception) {
		try {
			exception = JSON.parse(exception)[0]
			console.log(exception)
		} catch {
			// Keep the original exception text when it is not JSON.
		}
	}

	const errorParts = [
		url,
		errorData.exc_type,
		errorData._error_message || messages[0],
	].filter(Boolean)
	const error = new Error(errorParts.join(" "))
	error.exc_type = errorData.exc_type
	error.exc = exception
	error.response = response
	error.status = response?.status
	error.messages = messages

	return error
}

async function parseFrappeResponse(response, { url, returnFullLoginResponse = false }) {
	const data = await readResponseJson(response)

	if (response.ok) {
		if (data.docs || returnFullLoginResponse) {
			return data
		}

		if (data.exc) {
			try {
				console.groupCollapsed(url)
				const warning = JSON.parse(data.exc)
				for (let text of warning) {
					console.log(text)
				}
				console.groupEnd()
			} catch (error) {
				console.warn("Error printing debug messages", error)
			}
		}

		return data.message
	}

	throw buildRequestError({ url, response, data })
}

export async function frappeRequest(options = {}) {
	const method = normalizeMethod(options.method)
	const url = normalizeUrl(options.url)
	const fetchUrl = method === "GET" ? appendParams(url, options.params) : url
	const body =
		method === "GET" || !options.params ? undefined : JSON.stringify(options.params)

	try {
		const response = await fetch(fetchUrl, {
			method,
			headers: {
				...getFrappeHeaders(),
				...(options.headers || {}),
			},
			body,
		})

		return await parseFrappeResponse(response, {
			url,
			returnFullLoginResponse: url === "/api/method/login",
		})
	} catch (error) {
		if (!error.messages) {
			error.messages = [error.message || "Unable to reach the Frappe server"]
		}
		throw error
	}
}

export async function call(method, args = {}, options = {}) {
	const url = normalizeUrl(method)
	const response = await fetch(url, {
		method: "POST",
		headers: {
			...getFrappeHeaders(),
			...(options.headers || {}),
		},
		body: JSON.stringify(args || {}),
	})

	return await parseFrappeResponse(response, {
		url,
		returnFullLoginResponse: method === "login" || url === "/api/method/login",
	})
}
