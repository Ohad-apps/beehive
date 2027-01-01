package com.ohadapps.beehive

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/** One chat turn. role is "system", "user" or "assistant". */
data class ChatTurn(
    val role: String,
    val content: String,
    val reasoning: String? = null
)

data class ChatReply(
    val content: String,
    val reasoning: String?,
    val finishReason: String = ""
)

/**
 * Thinking effort per stage: chat and critique are light, drafting
 * thinks moderately (the live plan already holds the decisions, so
 * drafting is mostly formatting), factory-grade work thinks fully.
 */
enum class ThinkingMode { LOW, CRITIQUE, DRAFT, FULL, OFF }

data class CreatedIssue(val number: Int, val htmlUrl: String)

data class WorkflowRun(
    val id: Long,
    val name: String,
    val status: String,
    val conclusion: String,
    val htmlUrl: String,
    val createdAt: String,
    val runStartedAt: String,
    val updatedAt: String,
    val headBranch: String,
    val event: String
)

data class BeeStatus(
    val name: String,
    val state: String,
    val detail: String,
    val startedAt: String,
    val updatedAt: String,
    val thinking: String,
    val seconds: Double = 0.0
)

data class HiveStatus(
    val updatedAt: String,
    val bees: List<BeeStatus>,
    val links: List<Pair<String, String>>,
    val title: String = "",
    val issueNumber: Int = 0,
    val result: String = "",
    val judge: String = "",
    val destination: String = "",
    val type: String = "",
    val site: String = "",
    val fallbacks: List<String> = emptyList()
)

data class ProjectItem(
    val name: String,
    val site: String,
    val repo: String,
    val unjudged: Boolean
)

class ApiException(message: String, val code: Int = 0) : Exception(message)

/**
 * All network access for beehive: NVIDIA chat completions and the GitHub API.
 * Plain HttpURLConnection + org.json, no extra dependencies.
 * Keys are passed in per call and are never logged.
 */
object Api {

    const val MODEL = "nvidia/nemotron-3-ultra-550b-a55b"
    const val VISION_MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"

    // NVIDIA allows 40 requests/minute on the account. The app chat
    // self-limits to 20/minute, leaving headroom for a factory run
    // sharing the same account. Policy: queue and wait, never drop
    // or skip a message to fit the rate.
    private const val CHAT_MAX_PER_MINUTE = 20
    private const val CHAT_WINDOW_MS = 60_000L
    private val chatRequestTimes = ArrayDeque<Long>()

    private suspend fun acquireChatSlot(
        onWaiting: ((String?) -> Unit)? = null
    ) {
        while (true) {
            val waitMs = synchronized(chatRequestTimes) {
                val now = System.currentTimeMillis()
                while (chatRequestTimes.isNotEmpty() &&
                    now - chatRequestTimes.first() >= CHAT_WINDOW_MS
                ) {
                    chatRequestTimes.removeFirst()
                }
                if (chatRequestTimes.size < CHAT_MAX_PER_MINUTE) {
                    chatRequestTimes.addLast(now)
                    0L
                } else {
                    CHAT_WINDOW_MS - (now - chatRequestTimes.first()) + 10L
                }
            }
            if (waitMs <= 0L) {
                onWaiting?.invoke(null)
                return
            }
            // Queued for the next minute, never dropped, and the wait
            // is reported so the UI never looks silently stuck.
            onWaiting?.invoke(
                "Queued for quota (20/min in app), " +
                    "about ${(waitMs + 999) / 1000}s..."
            )
            delay(minOf(waitMs, 1_000L))
        }
    }
    private const val NVIDIA_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
    private const val REPO = "Ohad-apps/beehive"
    private const val GITHUB_API = "https://api.github.com"
    private const val RAW_BASE = "https://raw.githubusercontent.com/$REPO/main"

    // ------------------------------------------------------------------ chat

    /**
     * One non-streaming completion with retry on 429/5xx (backoff + jitter,
     * waiting state reported through [onWaiting], never a silent drop).
     * [responseSchema] switches to hosted json_schema structured output
     * (probed live 2027-01-01: works; nvext.guided_json is rejected).
     * finish_reason=length auto-continues when [allowContinuation].
     */
    suspend fun chat(
        apiKey: String,
        messages: List<ChatTurn>,
        temperature: Double = 0.8,
        thinking: ThinkingMode = ThinkingMode.LOW,
        model: String = MODEL,
        responseSchema: JSONObject? = null,
        maxTokens: Int = 16384,
        allowContinuation: Boolean = false,
        maxRetries: Int = 4,
        readTimeoutMs: Int = 600_000,
        onWaiting: ((String?) -> Unit)? = null
    ): ChatReply {
        var history = messages
        var combined = ""
        var reasoningAll: String? = null
        repeat(4) { part ->
            val reply = chatOnceWithRetry(
                apiKey, history, temperature, thinking, model,
                responseSchema, maxTokens, maxRetries, readTimeoutMs,
                onWaiting
            )
            combined += reply.content
            if (!reply.reasoning.isNullOrBlank()) {
                reasoningAll = ((reasoningAll ?: "") + reply.reasoning)
            }
            if (reply.finishReason != "length" || !allowContinuation) {
                return ChatReply(combined.trim(), reasoningAll, reply.finishReason)
            }
            // Continue exactly where it stopped instead of restarting.
            history = history + ChatTurn("assistant", reply.content) +
                ChatTurn(
                    "user",
                    "Continue exactly where you stopped. Do not repeat " +
                        "anything, do not restart, just continue."
                )
            if (part == 3) {
                return ChatReply(
                    combined.trim() + "\n\n[Reply truncated at the token limit.]",
                    reasoningAll, "length"
                )
            }
        }
        return ChatReply(combined.trim(), reasoningAll, "length")
    }

    private suspend fun chatOnceWithRetry(
        apiKey: String,
        messages: List<ChatTurn>,
        temperature: Double,
        thinking: ThinkingMode,
        model: String,
        responseSchema: JSONObject?,
        maxTokens: Int,
        maxRetries: Int,
        readTimeoutMs: Int,
        onWaiting: ((String?) -> Unit)?
    ): ChatReply {
        var attempt = 0
        while (true) {
            try {
                val reply = chatOnce(
                    apiKey, messages, temperature, thinking, model,
                    responseSchema, maxTokens, readTimeoutMs, onWaiting
                )
                onWaiting?.invoke(null)
                return reply
            } catch (e: ApiException) {
                attempt++
                val retryable = e.code == 429 || e.code in 500..599
                if (!retryable || attempt > maxRetries) {
                    onWaiting?.invoke(null)
                    throw e
                }
                val backoffMs = minOf(30_000L, 2_000L shl (attempt - 1)) +
                    (0..1000).random()
                onWaiting?.invoke(
                    if (e.code == 429) {
                        "Waiting for quota (40/min), retrying in " +
                            "${backoffMs / 1000}s..."
                    } else {
                        "NVIDIA hiccup (HTTP ${e.code}), retrying in " +
                            "${backoffMs / 1000}s..."
                    }
                )
                delay(backoffMs)
            }
        }
    }

    private fun thinkingKwargs(mode: ThinkingMode): JSONObject = when (mode) {
        // low_effort is accepted by the hosted API (probed 2027-01-01);
        // its effect on reasoning length was not measurable, but it is
        // harmless and matches NVIDIA's documented low-effort mode.
        ThinkingMode.LOW -> JSONObject()
            .put("enable_thinking", true)
            .put("low_effort", true)
        // Explicit small budget: low_effort does not cap reasoning
        // (probed live: it burned a whole 2048-token critique budget
        // on thinking and returned empty content).
        ThinkingMode.CRITIQUE -> JSONObject()
            .put("enable_thinking", true)
            .put("reasoning_budget", 1024)
        ThinkingMode.DRAFT -> JSONObject()
            .put("enable_thinking", true)
            .put("reasoning_budget", 4096)
        ThinkingMode.FULL -> JSONObject()
            .put("enable_thinking", true)
            .put("reasoning_budget", 8192)
        ThinkingMode.OFF -> JSONObject().put("enable_thinking", false)
    }

    private fun chatBody(
        messages: List<ChatTurn>,
        temperature: Double,
        thinking: ThinkingMode,
        model: String,
        responseSchema: JSONObject?,
        maxTokens: Int,
        stream: Boolean
    ): JSONObject {
        val msgs = JSONArray()
        for (turn in messages) {
            msgs.put(
                JSONObject()
                    .put("role", turn.role)
                    .put("content", turn.content)
            )
        }
        val body = JSONObject()
            .put("model", model)
            .put("messages", msgs)
            .put("temperature", temperature)
            .put("top_p", 0.95)
            .put("max_tokens", maxTokens)
            .put("stream", stream)
            .put("chat_template_kwargs", thinkingKwargs(thinking))
        if (responseSchema != null) {
            body.put(
                "response_format", JSONObject()
                    .put("type", "json_schema")
                    .put(
                        "json_schema", JSONObject()
                            .put("name", "beehive_structured")
                            .put("schema", responseSchema)
                            .put("strict", true)
                    )
            )
        }
        return body
    }

    @Volatile
    private var activeChatConnection: HttpURLConnection? = null

    /**
     * Disconnects the in-flight non-streaming completion, if any.
     * Coroutine cancellation alone cannot interrupt a blocking socket
     * read, so Cancel buttons call this too.
     */
    fun cancelActiveChat() {
        try {
            activeChatConnection?.disconnect()
        } catch (ignored: Exception) {
            // already closed
        }
        activeChatConnection = null
    }

    private suspend fun chatOnce(
        apiKey: String,
        messages: List<ChatTurn>,
        temperature: Double,
        thinking: ThinkingMode,
        model: String,
        responseSchema: JSONObject?,
        maxTokens: Int,
        readTimeoutMs: Int,
        onWaiting: ((String?) -> Unit)?
    ): ChatReply = withContext(Dispatchers.IO) {
        // Self-limit 20/min, queues instead of dropping, wait reported.
        acquireChatSlot(onWaiting)
        val body = chatBody(
            messages, temperature, thinking, model,
            responseSchema, maxTokens, stream = false
        )
        val text = http(
            method = "POST",
            url = NVIDIA_URL,
            headers = mapOf(
                "Authorization" to "Bearer $apiKey",
                "Content-Type" to "application/json",
                "Accept" to "application/json"
            ),
            body = body.toString(),
            readTimeoutMs = readTimeoutMs,
            trackActiveChat = true
        )
        val root = JSONObject(text)
        val choices = root.optJSONArray("choices")
            ?: throw ApiException("NVIDIA returned no choices.")
        if (choices.length() == 0) throw ApiException("NVIDIA returned no choices.")
        val choice = choices.optJSONObject(0)
            ?: throw ApiException("NVIDIA returned an empty choice.")
        val message = choice.optJSONObject("message")
            ?: throw ApiException("NVIDIA returned no message.")
        var content = messageText(message.opt("content"))
        val reasoning = message.pick("reasoning_content", "reasoning")
            .ifBlank { null }
        if (content.isBlank()) {
            content = if (reasoning != null) {
                "(The planning bee returned thinking but no final answer. Try again.)"
            } else {
                throw ApiException("NVIDIA returned an empty answer.")
            }
        }
        ChatReply(
            content.trim(), reasoning,
            choice.optString("finish_reason")
        )
    }

    /**
     * Streaming completion (SSE). [onDelta] receives (contentDelta,
     * reasoningDelta) as tokens arrive. Retry happens only before the
     * first token; a partial stream is never silently retried. Cancelling
     * the coroutine disconnects via [cancelActiveStream].
     */
    suspend fun chatStream(
        apiKey: String,
        messages: List<ChatTurn>,
        temperature: Double = 0.8,
        thinking: ThinkingMode = ThinkingMode.LOW,
        onWaiting: ((String?) -> Unit)? = null,
        onDelta: (String, String) -> Unit
    ): ChatReply {
        var attempt = 0
        while (true) {
            var gotToken = false
            try {
                val reply = chatStreamOnce(apiKey, messages, temperature, thinking) {
                        contentDelta, reasoningDelta ->
                    gotToken = true
                    onDelta(contentDelta, reasoningDelta)
                }
                onWaiting?.invoke(null)
                return reply
            } catch (e: ApiException) {
                attempt++
                val retryable = !gotToken &&
                    (e.code == 429 || e.code in 500..599)
                if (!retryable || attempt > 4) {
                    onWaiting?.invoke(null)
                    throw e
                }
                val backoffMs = minOf(30_000L, 2_000L shl (attempt - 1)) +
                    (0..1000).random()
                onWaiting?.invoke(
                    if (e.code == 429) {
                        "Waiting for quota (40/min), retrying in " +
                            "${backoffMs / 1000}s..."
                    } else {
                        "NVIDIA hiccup (HTTP ${e.code}), retrying in " +
                            "${backoffMs / 1000}s..."
                    }
                )
                delay(backoffMs)
            }
        }
    }

    @Volatile
    private var activeStreamConnection: HttpURLConnection? = null

    /** Disconnects the in-flight stream, if any (Stop button). */
    fun cancelActiveStream() {
        try {
            activeStreamConnection?.disconnect()
        } catch (ignored: Exception) {
            // already closed
        }
        activeStreamConnection = null
    }

    private suspend fun chatStreamOnce(
        apiKey: String,
        messages: List<ChatTurn>,
        temperature: Double,
        thinking: ThinkingMode,
        onDelta: (String, String) -> Unit
    ): ChatReply = withContext(Dispatchers.IO) {
        acquireChatSlot()
        val body = chatBody(
            messages, temperature, thinking, MODEL,
            responseSchema = null, maxTokens = 16384, stream = true
        )
        var connection: HttpURLConnection? = null
        try {
            connection = URL(NVIDIA_URL).openConnection() as HttpURLConnection
            activeStreamConnection = connection
            connection.requestMethod = "POST"
            connection.connectTimeout = 30_000
            connection.readTimeout = 300_000
            connection.setRequestProperty("User-Agent", "beehive-android/0.2.0")
            connection.setRequestProperty("Authorization", "Bearer $apiKey")
            connection.setRequestProperty("Content-Type", "application/json")
            connection.setRequestProperty("Accept", "text/event-stream")
            connection.doOutput = true
            connection.outputStream.use { out ->
                out.write(body.toString().toByteArray(Charsets.UTF_8))
            }
            val code = connection.responseCode
            if (code !in 200..299) {
                val text = connection.errorStream
                    ?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
                throw ApiException("HTTP $code: ${errorMessage(text)}", code)
            }
            val content = StringBuilder()
            val reasoning = StringBuilder()
            var finishReason = ""
            connection.inputStream.bufferedReader(Charsets.UTF_8).use { reader ->
                while (true) {
                    val line = reader.readLine() ?: break
                    val trimmed = line.trim()
                    if (!trimmed.startsWith("data:")) continue
                    val data = trimmed.removePrefix("data:").trim()
                    if (data == "[DONE]") break
                    val chunk = try {
                        JSONObject(data)
                    } catch (ignored: Exception) {
                        continue
                    }
                    val choice = chunk.optJSONArray("choices")
                        ?.optJSONObject(0) ?: continue
                    val delta = choice.optJSONObject("delta") ?: continue
                    val contentDelta = messageText(delta.opt("content"))
                    val reasoningDelta =
                        delta.pick("reasoning_content", "reasoning")
                    if (contentDelta.isNotEmpty() || reasoningDelta.isNotEmpty()) {
                        content.append(contentDelta)
                        reasoning.append(reasoningDelta)
                        withContext(Dispatchers.Main) {
                            onDelta(contentDelta, reasoningDelta)
                        }
                    }
                    val finish = choice.optString("finish_reason")
                    if (finish.isNotBlank() && finish != "null") {
                        finishReason = finish
                    }
                }
            }
            if (content.isBlank() && reasoning.isBlank()) {
                throw ApiException("NVIDIA returned an empty answer.")
            }
            ChatReply(
                content.toString().trim(),
                reasoning.toString().ifBlank { null },
                finishReason
            )
        } catch (e: ApiException) {
            throw e
        } catch (e: IOException) {
            throw ApiException(
                "Network error: ${e.message ?: e.javaClass.simpleName}"
            )
        } finally {
            if (activeStreamConnection === connection) {
                activeStreamConnection = null
            }
            connection?.disconnect()
        }
    }

    /**
     * Describes an attached image with the vision model (Ultra is
     * text-only). Returns structured English text for the plan.
     * A 503 from NVIDIA image screening surfaces as a visible error.
     */
    suspend fun describeImage(
        apiKey: String,
        jpegBase64: String,
        focus: String,
        onWaiting: ((String?) -> Unit)? = null
    ): String {
        val prompt = "Describe this image as a design reference for an app " +
            "spec. Focus on: $focus. Output short English sections: " +
            "Layout, Colors (hex estimates with roles), Components, " +
            "Typography, Text visible. Values only, no praise."
        // Vision needs a content array; build the body manually.
        var attempt = 0
        while (true) {
            try {
                val text = withContext(Dispatchers.IO) {
                    acquireChatSlot()
                    val content = JSONArray()
                        .put(
                            JSONObject().put("type", "text")
                                .put("text", prompt)
                        )
                        .put(
                            JSONObject().put("type", "image_url").put(
                                "image_url", JSONObject().put(
                                    "url",
                                    "data:image/jpeg;base64,$jpegBase64"
                                )
                            )
                        )
                    val body = JSONObject()
                        .put("model", VISION_MODEL)
                        .put(
                            "messages", JSONArray().put(
                                JSONObject().put("role", "user")
                                    .put("content", content)
                            )
                        )
                        .put("temperature", 0.6)
                        .put("max_tokens", 2048)
                        .put("stream", false)
                        .put(
                            "chat_template_kwargs",
                            JSONObject().put("enable_thinking", false)
                        )
                    http(
                        method = "POST",
                        url = NVIDIA_URL,
                        headers = mapOf(
                            "Authorization" to "Bearer $apiKey",
                            "Content-Type" to "application/json",
                            "Accept" to "application/json"
                        ),
                        body = body.toString(),
                        readTimeoutMs = 180_000
                    )
                }
                onWaiting?.invoke(null)
                val message = JSONObject(text).optJSONArray("choices")
                    ?.optJSONObject(0)?.optJSONObject("message")
                    ?: throw ApiException("Vision model returned no message.")
                val described = messageText(message.opt("content")).trim()
                if (described.isBlank()) {
                    throw ApiException("Vision model returned an empty description.")
                }
                return described
            } catch (e: ApiException) {
                attempt++
                val retryable = e.code == 429
                if (!retryable || attempt > 3) {
                    onWaiting?.invoke(null)
                    if (e.code == 503) {
                        throw ApiException(
                            "Image screening is unavailable right now " +
                                "(NVIDIA 503, known issue). The image was " +
                                "not described; try again later or describe " +
                                "it in words.",
                            503
                        )
                    }
                    throw e
                }
                onWaiting?.invoke("Waiting for quota (40/min), retrying...")
                delay(3_000L * attempt + (0..1000).random())
            }
        }
    }

    /** Repo names in the org, or null when the token cannot list them. */
    suspend fun listOrgRepos(githubToken: String): List<String>? =
        withContext(Dispatchers.IO) {
            try {
                val text = http(
                    method = "GET",
                    url = "$GITHUB_API/orgs/Ohad-apps/repos" +
                        "?per_page=100&type=all",
                    headers = githubHeaders(githubToken),
                    body = null,
                    readTimeoutMs = 30_000
                )
                val arr = JSONArray(text)
                val names = mutableListOf<String>()
                for (i in 0 until arr.length()) {
                    val name = arr.optJSONObject(i)?.optString("name") ?: ""
                    if (name.isNotBlank()) names.add(name)
                }
                names
            } catch (e: Exception) {
                null // scoped token may not list the org; caller warns
            }
        }

    private fun messageText(value: Any?): String = when (value) {
        is String -> value
        is JSONArray -> {
            val sb = StringBuilder()
            for (i in 0 until value.length()) {
                val part = value.optJSONObject(i)
                if (part != null) sb.append(part.optString("text"))
            }
            sb.toString()
        }
        else -> ""
    }

    // ---------------------------------------------------------------- issues

    suspend fun createIssue(
        githubToken: String,
        title: String,
        body: String
    ): CreatedIssue = withContext(Dispatchers.IO) {
        val payload = JSONObject().put("title", title).put("body", body)
        val text = http(
            method = "POST",
            url = "$GITHUB_API/repos/$REPO/issues",
            headers = githubHeaders(githubToken),
            body = payload.toString(),
            readTimeoutMs = 60_000
        )
        val root = JSONObject(text)
        CreatedIssue(
            number = root.optInt("number", -1),
            htmlUrl = root.optString("html_url")
        )
    }

    // ------------------------------------------------------------------ live

    /**
     * Latest factory run, or null if there are none. Filtered to the
     * factory workflow: the unfiltered list also returns app-CI and
     * screenshot runs, which made Live lie about what the bees do.
     */
    suspend fun latestRun(githubToken: String): WorkflowRun? =
        withContext(Dispatchers.IO) {
            val text = http(
                method = "GET",
                url = "$GITHUB_API/repos/$REPO/actions/workflows/" +
                    "factory.yml/runs?per_page=1",
                headers = githubHeaders(githubToken),
                body = null,
                readTimeoutMs = 30_000
            )
            val runs = JSONObject(text).optJSONArray("workflow_runs")
            if (runs == null || runs.length() == 0) {
                null
            } else {
                runs.optJSONObject(0)?.let { parseRun(it) }
            }
        }

    /** One workflow run by id, or null when GitHub no longer has it. */
    suspend fun runById(githubToken: String, runId: Long): WorkflowRun? =
        withContext(Dispatchers.IO) {
            val text = try {
                http(
                    method = "GET",
                    url = "$GITHUB_API/repos/$REPO/actions/runs/$runId",
                    headers = githubHeaders(githubToken),
                    body = null,
                    readTimeoutMs = 30_000
                )
            } catch (e: ApiException) {
                if (e.message?.startsWith("HTTP 404") == true) {
                    return@withContext null
                }
                throw e
            }
            parseRun(JSONObject(text))
        }

    private fun parseRun(r: JSONObject): WorkflowRun = WorkflowRun(
        id = r.optLong("id", -1L),
        name = r.optString("name").ifBlank { r.optString("display_title") },
        status = r.optString("status"),
        conclusion = r.optString("conclusion"),
        htmlUrl = r.optString("html_url"),
        createdAt = r.optString("created_at"),
        runStartedAt = r.optString("run_started_at"),
        updatedAt = r.optString("updated_at"),
        headBranch = r.optString("head_branch"),
        event = r.optString("event")
    )

    suspend fun cancelRun(githubToken: String, runId: Long) {
        withContext(Dispatchers.IO) {
            http(
                method = "POST",
                url = "$GITHUB_API/repos/$REPO/actions/runs/$runId/cancel",
                headers = githubHeaders(githubToken),
                body = null,
                readTimeoutMs = 30_000
            )
        }
    }

    suspend fun rerunRun(githubToken: String, runId: Long) {
        withContext(Dispatchers.IO) {
            http(
                method = "POST",
                url = "$GITHUB_API/repos/$REPO/actions/runs/$runId/rerun",
                headers = githubHeaders(githubToken),
                body = null,
                readTimeoutMs = 30_000
            )
        }
    }

    /**
     * status.json from the repo root on main.
     * Returns null when the file is not published yet (HTTP 404).
     *
     * Shape written by scripts/factory.py:
     * {
     *   "issue": 12, "title": "[beehive] my-app", "type": "web",
     *   "destination": "new:my-app",
     *   "bees": {
     *     "designer": {"state": "working", "seconds": 42.0, "thinking": "..."},
     *     "engineer": {...}, "programmer": {...}, "critic": {...}
     *   },
     *   "result": "published", "judge": "...", "fallbacks": [],
     *   "started": 1767000000, "site": "https://..."
     * }
     * The parser also tolerates a "bees" array and a few field-name variants.
     */
    suspend fun fetchStatus(): HiveStatus? = withContext(Dispatchers.IO) {
        val text = try {
            http(
                method = "GET",
                url = "$RAW_BASE/status.json?t=${System.currentTimeMillis()}",
                headers = mapOf("Accept" to "application/json"),
                body = null,
                readTimeoutMs = 30_000
            )
        } catch (e: ApiException) {
            if (e.message?.startsWith("HTTP 404") == true) return@withContext null
            throw e
        }
        parseStatus(JSONObject(text))
    }

    private fun parseStatus(root: JSONObject): HiveStatus {
        val bees = mutableListOf<BeeStatus>()
        val beeArray = root.optJSONArray("bees")
            ?: root.optJSONArray("agents")
            ?: root.optJSONArray("workers")
        if (beeArray != null) {
            for (i in 0 until beeArray.length()) {
                val obj = beeArray.optJSONObject(i) ?: continue
                bees.add(parseBee(obj, "Bee ${i + 1}"))
            }
        } else {
            // factory.py writes "bees" as an object keyed by lowercase name.
            val container = root.optJSONObject("bees") ?: root
            for (key in listOf("designer", "engineer", "programmer", "critic")) {
                val obj = container.optJSONObject(key)
                    ?: container.optJSONObject(key.replaceFirstChar { it.uppercase() })
                    ?: continue
                bees.add(parseBee(obj, key.replaceFirstChar { it.uppercase() }))
            }
        }

        val links = mutableListOf<Pair<String, String>>()
        for (arrayKey in listOf("links", "result_links", "results")) {
            val arr = root.optJSONArray(arrayKey) ?: continue
            for (i in 0 until arr.length()) {
                val obj = arr.optJSONObject(i)
                if (obj != null) {
                    val url = obj.pick("url", "href", "link")
                    val label = obj.pick("label", "name", "title").ifBlank { "Link" }
                    if (url.isNotBlank()) links.add(label to url)
                } else {
                    val url = arr.optString(i)
                    if (url.startsWith("http")) links.add("Link" to url)
                }
            }
        }
        val linkMap = root.optJSONObject("links")
        if (linkMap != null) {
            val keys = linkMap.keys()
            while (keys.hasNext()) {
                val label = keys.next()
                val url = linkMap.optString(label)
                if (url.startsWith("http")) links.add(label to url)
            }
        }
        for ((field, label) in listOf(
            "site" to "Site",
            "site_url" to "Site",
            "result_url" to "Result",
            "pr_url" to "Pull request",
            "issue_url" to "Issue"
        )) {
            val url = root.optString(field)
            if (url.startsWith("http")) links.add(label to url)
        }
        val issueNumber = root.optInt("issue", 0)
        if (issueNumber > 0) {
            links.add(
                "Issue #$issueNumber" to
                    "https://github.com/$REPO/issues/$issueNumber"
            )
        }
        val fallbacks = mutableListOf<String>()
        val fallbackArray = root.optJSONArray("fallbacks")
        if (fallbackArray != null) {
            for (i in 0 until fallbackArray.length()) {
                val entry = fallbackArray.optString(i)
                if (entry.isNotBlank()) fallbacks.add(entry)
            }
        }

        return HiveStatus(
            updatedAt = root.pick("updated_at", "updatedAt", "timestamp"),
            bees = bees,
            links = links.distinct(),
            title = root.optString("title"),
            issueNumber = issueNumber,
            result = root.optString("result"),
            judge = root.optString("judge"),
            destination = root.optString("destination"),
            type = root.optString("type"),
            site = root.optString("site"),
            fallbacks = fallbacks
        )
    }

    private fun parseBee(obj: JSONObject, fallbackName: String): BeeStatus =
        BeeStatus(
            name = obj.pick("name", "role", "bee").ifBlank { fallbackName },
            state = obj.pick("state", "status").ifBlank { "unknown" },
            detail = obj.pick("detail", "error", "message", "task", "summary"),
            startedAt = obj.pick("started_at", "startedAt", "start_time"),
            updatedAt = obj.pick("updated_at", "updatedAt"),
            thinking = obj.pick("thinking", "thinking_log", "log", "reasoning")
                .take(4000),
            seconds = obj.optDouble("seconds", 0.0)
        )

    // -------------------------------------------------------------- projects

    /**
     * projects.json from the repo root on main.
     * Returns null when the file is not published yet (HTTP 404).
     *
     * Canonical shape:
     * [{"name": "my-app", "site": "https://...", "repo": "https://github.com/...",
     *   "unjudged": false}]
     * An object with a "projects" array is also accepted.
     */
    suspend fun fetchProjects(): List<ProjectItem>? = withContext(Dispatchers.IO) {
        val text = try {
            http(
                method = "GET",
                url = "$RAW_BASE/projects.json?t=${System.currentTimeMillis()}",
                headers = mapOf("Accept" to "application/json"),
                body = null,
                readTimeoutMs = 30_000
            )
        } catch (e: ApiException) {
            if (e.message?.startsWith("HTTP 404") == true) return@withContext null
            throw e
        }
        val trimmed = text.trim()
        val array: JSONArray = if (trimmed.startsWith("[")) {
            JSONArray(trimmed)
        } else {
            val root = JSONObject(trimmed)
            root.optJSONArray("projects")
                ?: root.optJSONArray("items")
                ?: JSONArray()
        }
        val projects = mutableListOf<ProjectItem>()
        for (i in 0 until array.length()) {
            val obj = array.optJSONObject(i) ?: continue
            val name = obj.pick("name", "title", "slug")
            if (name.isBlank()) continue
            val unjudged = when {
                obj.has("unjudged") -> obj.optBoolean("unjudged", false) ||
                    obj.optString("unjudged").equals("true", ignoreCase = true)
                obj.has("judged") -> !obj.optBoolean("judged", true)
                else -> obj.pick("status", "verdict")
                    .contains("unjudged", ignoreCase = true)
            }
            projects.add(
                ProjectItem(
                    name = name,
                    site = obj.pick("site", "site_url", "url", "pages_url"),
                    repo = obj.pick("repo", "repo_url", "repository", "github_url"),
                    unjudged = unjudged
                )
            )
        }
        projects
    }

    // ------------------------------------------------------------------ http

    private fun githubHeaders(token: String): Map<String, String> {
        val headers = mutableMapOf(
            "Accept" to "application/vnd.github+json",
            "X-GitHub-Api-Version" to "2022-11-28",
            "Content-Type" to "application/json"
        )
        if (token.isNotBlank()) headers["Authorization"] = "Bearer $token"
        return headers
    }

    /**
     * Runs one request and returns the response body.
     * Throws ApiException with "HTTP <code>: <message>" on non-2xx,
     * or "Network error: ..." on IO failures.
     */
    private fun http(
        method: String,
        url: String,
        headers: Map<String, String>,
        body: String?,
        readTimeoutMs: Int,
        trackActiveChat: Boolean = false
    ): String {
        var connection: HttpURLConnection? = null
        try {
            connection = URL(url).openConnection() as HttpURLConnection
            if (trackActiveChat) activeChatConnection = connection
            connection.requestMethod = method
            connection.connectTimeout = 30_000
            connection.readTimeout = readTimeoutMs
            connection.setRequestProperty("User-Agent", "beehive-android/0.2.0")
            for ((key, value) in headers) connection.setRequestProperty(key, value)
            if (body != null) {
                connection.doOutput = true
                connection.outputStream.use { out ->
                    out.write(body.toByteArray(Charsets.UTF_8))
                }
            }
            val code = connection.responseCode
            val stream = if (code in 200..299) {
                connection.inputStream
            } else {
                connection.errorStream
            }
            val text = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
            if (code !in 200..299) {
                throw ApiException("HTTP $code: ${errorMessage(text)}", code)
            }
            return text
        } catch (e: ApiException) {
            throw e
        } catch (e: java.net.SocketTimeoutException) {
            throw ApiException(
                "NVIDIA did not answer within " +
                    "${readTimeoutMs / 1000}s. Try again, or use " +
                    "Format locally."
            )
        } catch (e: IOException) {
            throw ApiException("Network error: ${e.message ?: e.javaClass.simpleName}")
        } finally {
            if (trackActiveChat && activeChatConnection === connection) {
                activeChatConnection = null
            }
            connection?.disconnect()
        }
    }

    private fun errorMessage(body: String): String {
        val trimmed = body.trim()
        if (trimmed.startsWith("{")) {
            try {
                val obj = JSONObject(trimmed)
                val message = obj.pick("message", "detail", "error")
                if (message.isNotBlank()) return message.take(500)
                val errors = obj.optJSONArray("errors")
                if (errors != null && errors.length() > 0) {
                    val first = errors.optJSONObject(0)?.optString("message") ?: ""
                    if (first.isNotBlank()) return first.take(500)
                }
            } catch (ignored: Exception) {
                // fall through to the raw excerpt
            }
        }
        return trimmed.take(500).ifBlank { "empty response" }
    }
}

/** First non-blank string value among [keys]; numbers/booleans are stringified. */
private fun JSONObject.pick(vararg keys: String): String {
    for (key in keys) {
        if (!has(key) || isNull(key)) continue
        when (val value = opt(key)) {
            is String -> if (value.isNotBlank()) return value
            is Number, is Boolean -> return value.toString()
        }
    }
    return ""
}
