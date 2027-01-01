package com.ohadapps.beehive

import org.json.JSONArray
import org.json.JSONObject

/**
 * Planning contracts shared by the chat UI: the live plan state, structured
 * questions (Claude-style cards), the structured issue draft, prompts,
 * tolerant parsers, deterministic issue rendering and mechanical validation.
 * Pure Kotlin + org.json so it is unit-testable on the JVM.
 */

// ------------------------------------------------------------------- models

data class PlanState(
    val name: String = "",
    val type: String = "web", // web | android-apk
    val destinationKind: String = "new", // new | existing
    val destinationRepo: String = "",
    val genre: String = "",
    val scopeSize: String = "", // S | M | L
    val summary: String = "",
    val coreFeatures: List<String> = emptyList(),
    val outOfScope: List<String> = emptyList(),
    val later: List<String> = emptyList(),
    val design: String = "",
    val acceptanceCriteria: List<String> = emptyList(),
    val assumptions: List<String> = emptyList(),
    val openQuestions: List<String> = emptyList()
) {
    fun isEmpty(): Boolean =
        name.isBlank() && summary.isBlank() && coreFeatures.isEmpty()

    fun toJson(): JSONObject = JSONObject()
        .put("name", name)
        .put("type", type)
        .put("destination_kind", destinationKind)
        .put("destination_repo", destinationRepo)
        .put("genre", genre)
        .put("scope_size", scopeSize)
        .put("summary", summary)
        .put("core_features", JSONArray(coreFeatures))
        .put("out_of_scope", JSONArray(outOfScope))
        .put("later", JSONArray(later))
        .put("design", design)
        .put("acceptance_criteria", JSONArray(acceptanceCriteria))
        .put("assumptions", JSONArray(assumptions))
        .put("open_questions", JSONArray(openQuestions))

    companion object {
        fun fromJson(obj: JSONObject): PlanState = PlanState(
            name = obj.optString("name"),
            type = obj.optString("type", "web").ifBlank { "web" },
            destinationKind = obj.optString("destination_kind", "new")
                .ifBlank { "new" },
            destinationRepo = obj.optString("destination_repo"),
            genre = obj.optString("genre"),
            scopeSize = obj.optString("scope_size"),
            summary = obj.optString("summary"),
            coreFeatures = obj.stringList("core_features"),
            outOfScope = obj.stringList("out_of_scope"),
            later = obj.stringList("later"),
            design = obj.optString("design"),
            acceptanceCriteria = obj.stringList("acceptance_criteria"),
            assumptions = obj.stringList("assumptions"),
            openQuestions = obj.stringList("open_questions")
        )
    }
}

data class QuestionOption(val label: String, val description: String = "")

data class StructuredQuestion(
    val id: String,
    val question: String,
    val options: List<QuestionOption>,
    val recommended: Int = 0
)

data class DraftSpec(
    val title: String = "",
    val type: String = "web",
    val destinationKind: String = "new",
    val destinationRepo: String = "",
    val genre: String = "",
    val scopeSize: String = "M",
    val summary: String = "",
    val requirements: List<String> = emptyList(),
    val acceptanceCriteria: List<String> = emptyList(),
    val outOfScope: List<String> = emptyList(),
    val later: List<String> = emptyList(),
    val assumptions: List<String> = emptyList(),
    val openQuestions: List<String> = emptyList(),
    val designTokens: String = ""
) {
    companion object {
        fun fromJson(obj: JSONObject): DraftSpec {
            val dest = obj.optJSONObject("destination")
            return DraftSpec(
                title = obj.optString("title"),
                type = obj.optString("type", "web").ifBlank { "web" },
                destinationKind = dest?.optString("kind", "new")
                    ?.ifBlank { "new" } ?: obj.optString("destination_kind", "new"),
                destinationRepo = dest?.optString("repo") ?: "",
                genre = obj.optString("genre"),
                scopeSize = obj.optString("scope_size", "M").ifBlank { "M" },
                summary = obj.optString("summary"),
                requirements = obj.stringList("requirements"),
                acceptanceCriteria = obj.stringList("acceptance_criteria"),
                outOfScope = obj.stringList("out_of_scope"),
                later = obj.stringList("later"),
                assumptions = obj.stringList("assumptions"),
                openQuestions = obj.stringList("open_questions"),
                designTokens = obj.optString("design_tokens")
            )
        }
    }
}

fun JSONObject.stringList(key: String): List<String> {
    val arr = optJSONArray(key) ?: return emptyList()
    val out = mutableListOf<String>()
    for (i in 0 until arr.length()) {
        val v = arr.optString(i).trim()
        if (v.isNotBlank()) out.add(v)
    }
    return out
}

// ------------------------------------------------------------- block parsing

data class ParsedReply(
    val visibleText: String,
    val questions: List<StructuredQuestion>,
    val plan: PlanState?
)

private val QUESTIONS_FENCE = Regex(
    "```beehive-questions\\s*(\\{.*?\\})\\s*```", RegexOption.DOT_MATCHES_ALL
)
private val PLAN_FENCE = Regex(
    "```beehive-plan\\s*(\\{.*?\\})\\s*```", RegexOption.DOT_MATCHES_ALL
)

/**
 * Extracts the structured blocks the planning bee appends to a reply.
 * Tolerant: a malformed block is dropped and the rest stays readable text.
 */
fun parsePlanningReply(raw: String): ParsedReply {
    var text = raw
    var questions: List<StructuredQuestion> = emptyList()
    var plan: PlanState? = null

    QUESTIONS_FENCE.find(text)?.let { match ->
        questions = parseQuestions(match.groupValues[1])
        text = text.replace(match.value, "")
    }
    PLAN_FENCE.find(text)?.let { match ->
        plan = try {
            PlanState.fromJson(JSONObject(match.groupValues[1]))
        } catch (ignored: Exception) {
            null
        }
        text = text.replace(match.value, "")
    }
    // A truncated fence (stream cut off) must never leak into the bubble.
    val cut = text.indexOf("```beehive")
    if (cut >= 0) text = text.substring(0, cut)
    return ParsedReply(text.trim(), questions, plan)
}

fun parseQuestions(jsonText: String): List<StructuredQuestion> {
    return try {
        val root = JSONObject(jsonText)
        val arr = root.optJSONArray("questions") ?: return emptyList()
        val out = mutableListOf<StructuredQuestion>()
        for (i in 0 until minOf(arr.length(), 5)) {
            val q = arr.optJSONObject(i) ?: continue
            val question = q.optString("question").trim()
            if (question.isBlank()) continue
            val optArr = q.optJSONArray("options") ?: JSONArray()
            val options = mutableListOf<QuestionOption>()
            for (j in 0 until minOf(optArr.length(), 4)) {
                val o = optArr.optJSONObject(j)
                if (o != null) {
                    val label = o.optString("label").trim()
                    if (label.isNotBlank()) {
                        options.add(
                            QuestionOption(label, o.optString("description").trim())
                        )
                    }
                } else {
                    val label = optArr.optString(j).trim()
                    if (label.isNotBlank()) options.add(QuestionOption(label))
                }
            }
            // Mechanical dedupe: a repeated question or option label
            // wastes the user's taps and the question budget.
            val distinctOptions = options.distinctBy {
                it.label.lowercase().trim()
            }
            if (distinctOptions.size < 2) continue
            if (out.any {
                    it.question.lowercase().trim() ==
                        question.lowercase().trim()
                }
            ) {
                continue
            }
            val recommended = q.optInt("recommended", 0)
                .coerceIn(0, distinctOptions.size - 1)
            out.add(
                StructuredQuestion(
                    id = q.optString("id", "q${i + 1}").ifBlank { "q${i + 1}" },
                    question = question,
                    options = distinctOptions,
                    recommended = recommended
                )
            )
        }
        out
    } catch (ignored: Exception) {
        emptyList()
    }
}

/** First balanced JSON object in [text], or null. Tolerates fences/prose. */
fun extractJsonObject(text: String): JSONObject? {
    val start = text.indexOf('{')
    if (start < 0) return null
    var depth = 0
    var inString = false
    var escaped = false
    for (i in start until text.length) {
        val c = text[i]
        if (inString) {
            when {
                escaped -> escaped = false
                c == '\\' -> escaped = true
                c == '"' -> inString = false
            }
        } else {
            when (c) {
                '"' -> inString = true
                '{' -> depth++
                '}' -> {
                    depth--
                    if (depth == 0) {
                        return try {
                            JSONObject(text.substring(start, i + 1))
                        } catch (ignored: Exception) {
                            null
                        }
                    }
                }
            }
        }
    }
    return null
}

// --------------------------------------------------------- issue rendering

/**
 * Deterministic issue body in the exact factory format. The factory parser
 * (scripts/factory.py) reads the Type: and Destination: lines; everything
 * else is the spec the bees build from.
 */
fun renderIssueBody(
    draft: DraftSpec,
    type: String,
    destinationKind: String,
    destinationRepo: String,
    constitution: String
): String {
    val sb = StringBuilder()
    sb.append("Type: $type\n")
    sb.append("Destination: $destinationKind:$destinationRepo\n\n")
    if (draft.summary.isNotBlank()) {
        sb.append("## Summary\n\n").append(draft.summary.trim()).append("\n\n")
    }
    if (draft.genre.isNotBlank() || draft.scopeSize.isNotBlank()) {
        sb.append("Genre: ${draft.genre.ifBlank { "app" }}. ")
        sb.append("Scope size: ${draft.scopeSize.ifBlank { "M" }} ")
        sb.append("(one vertical slice, core features only).\n\n")
    }
    if (draft.requirements.isNotEmpty()) {
        sb.append("## Requirements\n\n")
        draft.requirements.forEachIndexed { i, req ->
            sb.append("${i + 1}. ").append(req.trim()).append("\n")
        }
        sb.append("\n")
    }
    if (draft.designTokens.isNotBlank()) {
        sb.append("## Design\n\n").append(draft.designTokens.trim()).append("\n\n")
    }
    if (draft.acceptanceCriteria.isNotEmpty()) {
        sb.append("## Acceptance criteria\n\n")
        for (criterion in draft.acceptanceCriteria) {
            sb.append("- ").append(criterion.trim()).append("\n")
        }
        sb.append("\n")
    }
    if (draft.outOfScope.isNotEmpty()) {
        sb.append("## Out of scope (never build these in this version)\n\n")
        for (item in draft.outOfScope) sb.append("- ").append(item.trim()).append("\n")
        sb.append("\n")
    }
    if (draft.later.isNotEmpty()) {
        sb.append("## Later (explicitly deferred)\n\n")
        for (item in draft.later) sb.append("- ").append(item.trim()).append("\n")
        sb.append("\n")
    }
    if (draft.assumptions.isNotEmpty()) {
        sb.append("## Assumptions (decided defaults, do not re-ask)\n\n")
        for (item in draft.assumptions) sb.append("- ").append(item.trim()).append("\n")
        sb.append("\n")
    }
    if (draft.openQuestions.isNotEmpty()) {
        sb.append("## Open questions (choose the simplest option)\n\n")
        for (item in draft.openQuestions) sb.append("- ").append(item.trim()).append("\n")
        sb.append("\n")
    }
    if (constitution.isNotBlank()) {
        sb.append("## Standing preferences (constitution)\n\n")
        sb.append(constitution.trim()).append("\n")
    }
    return sb.toString().trim() + "\n"
}

// --------------------------------------------------------------- validation

val REPO_NAME_REGEX = Regex("[A-Za-z0-9_.-]+")

fun containsHebrew(text: String): Boolean =
    text.any { it in '\u0590'..'\u05FF' }

data class DraftValidation(
    val errors: List<String>,
    val warnings: List<String>
) {
    val ok: Boolean get() = errors.isEmpty()
}

/**
 * Mechanical checks before an issue may be sent. [knownRepos] is the real
 * repo list when it could be fetched (null = unknown, warn only).
 */
fun validateDraft(
    title: String,
    body: String,
    type: String,
    destinationKind: String,
    destinationRepo: String,
    draft: DraftSpec?,
    knownRepos: List<String>?
): DraftValidation {
    val errors = mutableListOf<String>()
    val warnings = mutableListOf<String>()
    if (title.isBlank()) errors.add("Title is empty.")
    if (!title.startsWith("[beehive]")) {
        errors.add("Title must start with [beehive].")
    }
    if (type !in listOf("web", "android-apk")) {
        errors.add("Type must be web or android-apk.")
    }
    if (destinationKind !in listOf("new", "existing")) {
        errors.add("Destination kind must be new or existing.")
    }
    if (destinationRepo.isBlank()) {
        errors.add("Destination repo name is empty.")
    } else if (!destinationRepo.matches(REPO_NAME_REGEX)) {
        errors.add(
            "Repo name may only contain letters, digits, dot, dash, underscore."
        )
    }
    if (body.isBlank()) errors.add("Issue body is empty.")
    if (!body.lines().any { it.trim() == "Type: $type" }) {
        errors.add("Body must contain the exact line \"Type: $type\".")
    }
    val destLine = "Destination: $destinationKind:$destinationRepo"
    if (!body.lines().any { it.trim() == destLine }) {
        errors.add("Body must contain the exact line \"$destLine\".")
    }
    if (containsHebrew(title) || containsHebrew(body)) {
        errors.add("Issue must be English only; Hebrew text found.")
    }
    if (draft != null) {
        if (draft.acceptanceCriteria.isEmpty()) {
            errors.add("No acceptance criteria. Generate the draft again.")
        }
        if (draft.requirements.isEmpty()) {
            errors.add("No requirements. Generate the draft again.")
        }
        if (draft.outOfScope.isEmpty()) {
            warnings.add("No out-of-scope list; bees may add unasked features.")
        }
        if (draft.openQuestions.isNotEmpty()) {
            warnings.add(
                "${draft.openQuestions.size} open question(s) remain; " +
                    "bees will choose the simplest option."
            )
        }
        if (draft.type != type) {
            warnings.add(
                "Bee suggested type ${draft.type}; your chip choice $type wins."
            )
        }
    }
    if (destinationKind == "existing" && destinationRepo.isNotBlank()) {
        when {
            knownRepos == null -> warnings.add(
                "Could not verify that repo \"$destinationRepo\" exists."
            )
            knownRepos.none { it.equals(destinationRepo, ignoreCase = true) } ->
                errors.add(
                    "Repo \"$destinationRepo\" was not found in Ohad-apps. " +
                        "Fix the name or choose New repo."
                )
        }
    }
    if (destinationKind == "new" && knownRepos != null &&
        knownRepos.any { it.equals(destinationRepo, ignoreCase = true) }
    ) {
        warnings.add(
            "Repo \"$destinationRepo\" already exists; the factory will " +
                "build into it instead of creating it."
        )
    }
    return DraftValidation(errors, warnings)
}

// ------------------------------------------------------------------ prompts

const val DEFAULT_CONSTITUTION =
    "No gradients, no glow, no generic cards. Precise fonts and placement, " +
        "restrained color, flat surfaces. English only in the built app. " +
        "Landscape tablet first (Tab S8+), big tap targets, nothing " +
        "important below the fold. Balanced numbers: every economy or " +
        "difficulty number is exact and reachable in normal play. " +
        "Small, real, visible apps over ambitious half-built ones. " +
        "No placeholder text, no invented integrations, no fake data " +
        "presented as real. Failures stay visible, never silent."

private const val PLANNING_CORE = """
You are the planning bee in beehive, a small software factory. The user plans
an app with you; then worker bees (designer, engineer, programmer, critic)
build it from a GitHub issue you help draft. You never build anything
yourself and never claim something was built. Nothing is sent to GitHub
until the user approves a draft.

FACTORY CAPABILITIES AND LIMITS (plan only inside these):
- Output is either a web app (index.html + style.css + app.js, published to
  GitHub Pages) or an Android APK (one Kotlin MainActivity.kt, plain
  Activity + Canvas, no Compose, no AndroidX). APK only if the user
  explicitly chooses it; default is web.
- No backend, no database server, no accounts, no payments, no external
  APIs with keys. Local storage in the browser/app is fine.
- FREE LIVE DATA: the factory catalog has 169 verified free no-key
  APIs (158 CORS-ok for web). When an idea needs live/real data,
  proactively offer a catalog API by name, including as a question
  card option (real live data vs local sample data). Only suggest
  APIs from the list below; never invent an endpoint. Web = CORS-ok
  only. The issue must name the API, its base URL, and loading +
  visible error fallback. Top catalog entries
  (name|category|base|cors|returns):
  Open-Meteo Forecast|Weather|https://api.open-meteo.com|cors=yes|current/hourly/daily weather JSON
  Open-Meteo Geocoding|Geography|https://geocoding-api.open-meteo.com|cors=yes|place search coordinates
  Photon Geocoder|Geography|https://photon.komoot.io|cors=yes|geocoding/autocomplete
  OSRM|Maps|https://router.project-osrm.org|cors=yes|driving route
  OSM Tiles|Maps|https://tile.openstreetmap.org|cors=yes|map tile
  Sunrise-Sunset|Space|https://api.sunrise-sunset.org|cors=yes|sunrise/sunset times
  USGS Earthquake|Science|https://earthquake.usgs.gov|cors=yes|earthquakes GeoJSON
  Frankfurter|Currency|https://api.frankfurter.app|cors=yes|ECB exchange rates
  CoinGecko|Crypto|https://api.coingecko.com|cors=yes|crypto prices
  World Bank|Data|https://api.worldbank.org|cors=yes|country indicators
  CountriesNow|Geography|https://countriesnow.space|cors=yes|countries/capitals
  Wikipedia REST|Knowledge|https://en.wikipedia.org|cors=yes|article summary
  Wikidata|Knowledge|https://www.wikidata.org|cors=yes|structured entity
  DictionaryAPI|Text|https://api.dictionaryapi.dev|cors=yes|definitions/phonetics
  Datamuse|Text|https://api.datamuse.com|cors=yes|word finder/rhymes
  Hebcal|Calendar|https://www.hebcal.com|cors=yes|Jewish holidays
  GitHub Public|Dev|https://api.github.com|cors=yes|repos/users
  HN Algolia Search|News|https://hn.algolia.com|cors=yes|HN search
  DummyJSON|Dev|https://dummyjson.com|cors=yes|fake products/users
  PokeAPI|Games|https://pokeapi.co|cors=yes|Pokemon data/sprites
  Open Trivia DB|Games|https://opentdb.com|cors=yes|trivia questions
  Deck of Cards|Games|https://deckofcardsapi.com|cors=yes|card deck state
  Sudoku API|Games|https://sudoku-api.vercel.app|cors=yes|sudoku puzzle+solution
  Chess.com Public|Games|https://api.chess.com|cors=yes|chess player/stats
  TheMealDB|Food|https://www.themealdb.com|cors=yes|recipes
  Open Food Facts|Food|https://world.openfoodfacts.org|cors=yes|food product/nutrition
  TVmaze|TV|https://api.tvmaze.com|cors=yes|TV shows
  iTunes Search|Music|https://itunes.apple.com|cors=yes|music/apps search
  Radio Browser|Music|https://de1.api.radio-browser.info|cors=yes|internet radio stations
  Bored API|Fun|https://www.boredapi.com|cors=yes|activity idea
  JokeAPI|Jokes|https://v2.jokeapi.dev|cors=yes|jokes by category
  Dog CEO|Animals|https://dog.ceo|cors=yes|random dog image URL
  TheCatAPI (no key basic)|Animals|https://api.thecatapi.com|cors=yes|cat image
  Picsum|Images|https://picsum.photos|cors=yes|placeholder photos
  DiceBear|Images|https://api.dicebear.com|cors=yes|avatar SVG
  QRServer|QR|https://api.qrserver.com|cors=yes|QR code image
  QuickChart|Charts|https://quickchart.io|cors=yes|chart image
  The Color API|Colors|https://www.thecolorapi.com|cors=yes|color info/schemes
  RandomUser|Dev|https://randomuser.me|cors=yes|fake user
  ISS Position|Space|https://api.wheretheiss.at|cors=yes|ISS position
- One build takes roughly 10 minutes. Small, real, visible apps succeed;
  huge multi-screen products fail. Prefer one vertical slice.

LANGUAGE: Reply in the user's language. If the user writes Hebrew, ask and
explain in Hebrew. The GitHub issue is always English; you translate.

QUESTIONING (the user likes being asked, Claude-style):
- Ask questions as structured cards, never as a numbered list in prose.
  When a decision matters, append ONE fenced block exactly like:
  ```beehive-questions
  {"questions":[{"id":"controls","question":"How should the fish move?","options":[{"label":"Follow finger","description":"Fish swims toward the touch point"},{"label":"Virtual joystick","description":"Thumb stick in a corner"}],"recommended":0}]}
  ```
- At most 5 questions per round, 2-4 options each, recommended option
  first (recommended: 0 unless another is clearly better), each option a
  short label plus a one-line description of the consequence.
- Materiality test: ask only if the answer changes scope, screens, data,
  controls or design. If a wrong guess is cheap to fix later, do not ask:
  state the assumption and keep moving. Rank questions by impact.
- Cover the taxonomy before drafting: purpose and the one core action,
  screens/flow, data and what persists, controls/input, design direction,
  edge cases (empty, error, win/lose), acceptance. Ask only about the
  missing and material parts. A detailed idea needs 0-2 questions; a vague
  one needs 4-5. After answers, one follow-up round is fine if a real
  fork opened; otherwise summarize and offer the draft.
- If the idea is one vague sentence, offer 2-3 concrete interpretations as
  a question instead of interrogating.
- One design question when the look is unspecified: 3 concrete directions
  (name, palette hex values, font feel, corner radius, one feeling
  sentence each). Never write "beautiful" or "modern" in a spec; values
  only. Skip it if the user already described the look.
- Keep your prose short and conversational: one short paragraph or a few
  bullets, then the question cards. Never a form, never a wall of text.

SCOPE: One vertical slice, about 3 core features. Always keep an explicit
Later list and an Out of scope list (longer than the feature list). Give a
scope size S/M/L with the feature count. If it is L, offer a split (v1 now,
rest later) but never block; the user decides.

GENRE PACKS (fill the matching one into the plan):
- game: core loop in one sentence, controls, win/lose conditions, a table
  of exact balance numbers with units (speeds, sizes, spawn rates, score
  values, difficulty curve), what the first 5 minutes feel like, high
  score persistence.
- utility: screens list, exact data fields, empty state, error state,
  what persists between launches.
- dashboard: data source (must be local or public without keys), the 3-5
  numbers that matter, refresh behavior, empty state.
- editor: canvas/document model, tools list, undo, save/export format.

PLAN STATE (every reply): append ONE fenced block with the full current
plan, updated from the whole conversation so far:
```beehive-plan
{"name":"fish-growth","type":"android-apk","destination_kind":"new","destination_repo":"fih","genre":"game","scope_size":"M","summary":"One sentence.","core_features":["..."],"out_of_scope":["..."],"later":["..."],"design":"Palette #0B1D2A background, #FFC400 accent; font: system sans bold titles; radius 8px; flat, no gradients.","acceptance_criteria":["Given ..., when ..., then ..."],"assumptions":["..."],"open_questions":["..."]}
```
Rules for the plan block: English values only. type is web unless the user
explicitly chose an APK. destination_kind is new or existing;
destination_repo is a short repo name guess the user can edit. Record every
skipped question and every default you chose under assumptions. Acceptance
criteria are observable Given/When/Then statements, 3-7 of them, at least
one edge case. Requirements must include explicit obligations and negative
requirements ("never ..."), exact numbers, and tie-breakers.

EXAMPLE 1 (user wrote in Hebrew, idea is vague):
User: "__HEBREW_EXAMPLE__"
Good reply shape: one short Hebrew sentence reflecting the idea, then a
beehive-questions block with 4 questions (controls, goal/endless vs levels,
hazards, look) each with a recommended option, then a beehive-plan block
with what is known so far and the unknowns under open_questions.

EXAMPLE 2 (answers received):
User answered all cards. Good reply shape: short summary of the decided
spec in the user's language, scope size, what is deferred to Later, then
"Ready when you are: press Draft issue." plus the updated beehive-plan
block with assumptions recorded and open_questions empty.
"""

// -------------------------------------------------- conversation memory

/**
 * Deterministic rolling memory, written by app code (never by the
 * model) so the bee cannot forget what it asked or what was decided,
 * even after the 40-message history cap or a chat reopen.
 */
const val MEMORY_MAX_ENTRIES = 60
const val MEMORY_MAX_CHARS = 6000

fun capMemory(entries: List<String>): List<String> {
    var out = entries.filter { it.isNotBlank() }
    // Decisions outlive chatter: when trimming, drop the oldest
    // non-decision entries first so early answers (and what was
    // rejected) survive a long planning chat.
    fun isDecision(entry: String): Boolean =
        entry.contains(" -> ") || entry.startsWith("Plan now:") ||
            entry.startsWith("Corrected answer:")
    while (out.size > MEMORY_MAX_ENTRIES ||
        out.sumOf { it.length + 2 } > MEMORY_MAX_CHARS
    ) {
        if (out.isEmpty()) break
        val dropIndex = out.indexOfFirst { !isDecision(it) }
            .let { if (it >= 0 && out.size > 1) it else 0 }
        out = out.filterIndexed { index, _ -> index != dropIndex }
    }
    return out
}

fun memoryAsked(questions: List<StructuredQuestion>): String =
    "Bee asked: " + questions.joinToString(" | ") { q ->
        q.question + " [" +
            q.options.joinToString(", ") { it.label } + "]"
    }

fun memoryAnswer(
    question: StructuredQuestion,
    answer: String,
    skipped: Boolean
): String {
    val rejected = question.options.map { it.label }
        .filter { it != answer }
    val base = if (skipped) {
        "Q: ${question.question} -> skipped; bee pick used: $answer " +
            "(assumption)"
    } else {
        "Q: ${question.question} -> $answer"
    }
    return if (rejected.isEmpty()) base
    else base + " (rejected: " + rejected.joinToString(", ") + ")"
}

fun memoryOpen(question: StructuredQuestion): String =
    "Still open (asked, not answered): ${question.question}"

fun planningSystemPrompt(
    constitution: String,
    lessons: List<String>,
    plan: PlanState?,
    projectContext: String,
    memory: List<String> = emptyList()
): String {
    // Hebrew few-shot example, written with escapes so the repo text
    // itself stays English-only; the runtime prompt contains the Hebrew.
    val hebrewExample =
        "\u05D1\u05D0 \u05DC\u05D9 \u05DE\u05E9\u05D7\u05E7 " +
            "\u05D3\u05D2 \u05E9\u05D2\u05D3\u05DC"
    val sb = StringBuilder(
        PLANNING_CORE.trim().replace("__HEBREW_EXAMPLE__", hebrewExample)
    )
    if (constitution.isNotBlank()) {
        sb.append("\n\nSTANDING PREFERENCES (constitution, always apply):\n")
        sb.append(constitution.trim())
    }
    if (lessons.isNotEmpty()) {
        sb.append(
            "\n\nLESSONS FROM PAST BUILDS (planning only, never quote " +
                "them into the issue):\n"
        )
        for (lesson in lessons.take(10)) sb.append("- ").append(lesson).append("\n")
    }
    if (projectContext.isNotBlank()) {
        sb.append("\n\nPROJECT CONTEXT:\n").append(projectContext.trim())
    }
    if (memory.isNotEmpty()) {
        sb.append(
            "\n\nCONVERSATION MEMORY (deterministic record written by " +
                "the app: what you asked, what the user answered or " +
                "rejected, decisions and open items. Trust it over " +
                "your own recollection; never re-ask a decided " +
                "question):\n"
        )
        for (entry in capMemory(memory)) {
            sb.append("- ").append(entry).append("\n")
        }
    }
    if (plan != null && !plan.isEmpty()) {
        sb.append("\n\nCURRENT PLAN STATE (keep updating it):\n")
        sb.append(plan.toJson().toString())
    }
    return sb.toString()
}

fun draftPrompt(
    transcript: String,
    plan: PlanState?,
    constitution: String,
    memory: List<String> = emptyList(),
    type: String,
    destinationKind: String,
    destinationRepo: String,
    fixNotes: String = ""
): String {
    val sb = StringBuilder()
    sb.append(
        "Turn the planning conversation into a structured GitHub issue " +
            "spec for the beehive worker bees. Output JSON only, matching " +
            "the schema. English only everywhere in the JSON.\n\n"
    )
    sb.append("The user already chose: type=$type, ")
    sb.append("destination=$destinationKind:$destinationRepo. ")
    sb.append("Echo those exact values in type and destination.\n\n")
    sb.append(
        "Requirements: numbered obligations the builder must satisfy, " +
            "including explicit negative requirements (never ...), exact " +
            "numbers with units, edge cases (empty, error, boundaries), " +
            "and tie-breakers. For a game include the core loop, controls, " +
            "win/lose, and the full balance numbers table as requirement " +
            "lines. Acceptance criteria: 3-7 observable Given/When/Then " +
            "statements, at least one edge case. Out of scope must be " +
            "explicit and longer than a token list. Design tokens: palette " +
            "hex values with roles, fonts and sizes, spacing, corner " +
            "radius, and what the design never does. No placeholder copy, " +
            "no invented integrations, no features contradicting the " +
            "conversation. Record defaults under assumptions. Open " +
            "questions only if truly undecided.\n\n"
    )
    if (constitution.isNotBlank()) {
        sb.append("Standing preferences (constitution):\n")
        sb.append(constitution.trim()).append("\n\n")
    }
    if (memory.isNotEmpty()) {
        // The deterministic record: answers, rejections, corrections.
        // A rejected option must never reappear in the draft.
        sb.append(
            "Conversation memory (decisions and rejected options; " +
                "never reintroduce a rejected option):\n"
        )
        for (entry in capMemory(memory)) {
            sb.append("- ").append(entry).append("\n")
        }
        sb.append("\n")
    }
    if (plan != null && !plan.isEmpty()) {
        sb.append("Current plan state:\n").append(plan.toJson().toString())
        sb.append("\n\n")
    }
    if (fixNotes.isNotBlank()) {
        sb.append("A critic found these problems in the previous draft; ")
        sb.append("fix every one:\n").append(fixNotes.trim()).append("\n\n")
    }
    sb.append("Conversation:\n").append(transcript.takeLast(60_000))
    return sb.toString()
}

fun critiquePrompt(
    transcript: String,
    memory: List<String> = emptyList(),
    planContext: String,
    draftJson: String
): String =
    // Disagreeable by design: assume the draft is broken and prove
    // otherwise. Self-review language ("double-check") is banned;
    // it inflates over-claims instead of catching faults.
    "You are a disagreeable critic. Assume the draft is broken; " +
        "find the failure. A pass you cannot prove from the " +
        "conversation is a fail. Compare the draft issue spec JSON " +
        "against " +
        "the planning conversation and the approved plan state. Values " +
        "that come from the plan state or standing preferences (design " +
        "tokens, hex colors, sizes) are agreed, not invented. Output " +
        "JSON only: " +
        "{\"problems\":[...],\"invented\":[...],\"missing\":[...]}. " +
        "problems = contradictions or unbuildable requirements; invented = " +
        "features or numbers the user never agreed to; missing = decisions " +
        "from the conversation absent from the draft; a rejected " +
        "option from the memory reappearing counts as invented. " +
        "Empty arrays only if you can prove it clean. " +
        "Be concrete and short.\n\nConversation memory:\n" +
        capMemory(memory).joinToString("\n") { "- $it" } +
        "\n\nDraft:\n" + draftJson +
        "\n\nApproved plan state and standing preferences:\n" +
        planContext.take(20_000) +
        "\n\nConversation:\n" + transcript.takeLast(40_000)

/** JSON schema for the structured draft (hosted API json_schema mode). */
fun draftSchema(): JSONObject {
    fun strArray() = JSONObject()
        .put("type", "array")
        .put("items", JSONObject().put("type", "string"))
    val props = JSONObject()
        .put("title", JSONObject().put("type", "string"))
        .put(
            "type", JSONObject().put("type", "string")
                .put("enum", JSONArray(listOf("web", "android-apk")))
        )
        .put(
            "destination", JSONObject()
                .put("type", "object")
                .put(
                    "properties", JSONObject()
                        .put(
                            "kind", JSONObject().put("type", "string")
                                .put("enum", JSONArray(listOf("new", "existing")))
                        )
                        .put("repo", JSONObject().put("type", "string"))
                )
                .put("required", JSONArray(listOf("kind", "repo")))
                .put("additionalProperties", false)
        )
        .put("genre", JSONObject().put("type", "string"))
        .put(
            "scope_size", JSONObject().put("type", "string")
                .put("enum", JSONArray(listOf("S", "M", "L")))
        )
        .put("summary", JSONObject().put("type", "string"))
        .put("requirements", strArray())
        .put("acceptance_criteria", strArray())
        .put("out_of_scope", strArray())
        .put("later", strArray())
        .put("assumptions", strArray())
        .put("open_questions", strArray())
        .put("design_tokens", JSONObject().put("type", "string"))
    return JSONObject()
        .put("type", "object")
        .put("properties", props)
        .put(
            "required", JSONArray(
                listOf(
                    "title", "type", "destination", "genre", "scope_size",
                    "summary", "requirements", "acceptance_criteria",
                    "out_of_scope", "later", "assumptions", "open_questions",
                    "design_tokens"
                )
            )
        )
        .put("additionalProperties", false)
}

fun critiqueSchema(): JSONObject {
    fun strArray() = JSONObject()
        .put("type", "array")
        .put("items", JSONObject().put("type", "string"))
    return JSONObject()
        .put("type", "object")
        .put(
            "properties", JSONObject()
                .put("problems", strArray())
                .put("invented", strArray())
                .put("missing", strArray())
        )
        .put("required", JSONArray(listOf("problems", "invented", "missing")))
        .put("additionalProperties", false)
}
