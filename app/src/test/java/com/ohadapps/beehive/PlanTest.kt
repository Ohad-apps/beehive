package com.ohadapps.beehive

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PlanTest {

    @Test
    fun parsesQuestionsAndPlanBlocks() {
        val raw = """
            Here is my thinking.
            ```beehive-questions
            {"questions":[{"id":"controls","question":"How should it move?","options":[{"label":"Follow finger","description":"Precise"},{"label":"Joystick","description":"Arcade"}],"recommended":0}]}
            ```
            ```beehive-plan
            {"name":"fish","type":"android-apk","destination_kind":"new","destination_repo":"fih","genre":"game","scope_size":"M","summary":"Eat and grow.","core_features":["Eat"],"out_of_scope":["Accounts"],"later":[],"design":"#0B1D2A","acceptance_criteria":["Given x, when y, then z"],"assumptions":[],"open_questions":[]}
            ```
        """.trimIndent()
        val parsed = parsePlanningReply(raw)
        assertEquals("Here is my thinking.", parsed.visibleText)
        assertEquals(1, parsed.questions.size)
        assertEquals(2, parsed.questions[0].options.size)
        assertEquals(0, parsed.questions[0].recommended)
        assertNotNull(parsed.plan)
        assertEquals("fih", parsed.plan?.destinationRepo)
    }

    @Test
    fun malformedBlocksFallBackToText() {
        val parsed = parsePlanningReply("Hello ```beehive-questions {broken")
        assertEquals("Hello", parsed.visibleText)
        assertTrue(parsed.questions.isEmpty())
        assertNull(parsed.plan)
    }

    @Test
    fun questionCapAndOptionCap() {
        val many = (1..8).joinToString(",") { i ->
            """{"id":"q$i","question":"Q$i?","options":["a","b","c","d","e"],"recommended":9}"""
        }
        val questions = parseQuestions("""{"questions":[$many]}""")
        assertEquals(5, questions.size)
        assertEquals(4, questions[0].options.size)
        assertEquals(3, questions[0].recommended)
    }

    @Test
    fun extractJsonFromProseAndFences() {
        val obj = extractJsonObject("Sure!\n```json\n{\"a\":{\"b\":1}}\n```")
        assertNotNull(obj)
        assertEquals(1, obj?.getJSONObject("a")?.getInt("b"))
        assertNull(extractJsonObject("no json here"))
    }

    @Test
    fun rendersFactoryFormat() {
        val draft = DraftSpec(
            title = "Fish",
            type = "android-apk",
            destinationKind = "new",
            destinationRepo = "fih",
            summary = "Eat smaller fish.",
            requirements = listOf("Fish follows finger.", "Never show ads."),
            acceptanceCriteria = listOf(
                "Given a smaller fish, when touched, then score grows."
            ),
            outOfScope = listOf("Accounts"),
            designTokens = "Background #0B1D2A."
        )
        val body = renderIssueBody(
            draft, "android-apk", "new", "fih", "No gradients."
        )
        assertTrue(body.lines().any { it == "Type: android-apk" })
        assertTrue(body.lines().any { it == "Destination: new:fih" })
        assertTrue(body.contains("## Acceptance criteria"))
        assertTrue(body.contains("## Out of scope"))
        assertTrue(body.contains("No gradients."))
    }

    @Test
    fun validationCatchesHebrewAndMissingCriteria() {
        val draft = DraftSpec(title = "x")
        val bad = validateDraft(
            title = "[beehive] x",
            body = "Type: web\nDestination: new:app\n\n\u05E9\u05DC\u05D5\u05DD",
            type = "web",
            destinationKind = "new",
            destinationRepo = "app",
            draft = draft,
            knownRepos = listOf("other")
        )
        assertFalse(bad.ok)
        assertTrue(bad.errors.any { it.contains("Hebrew") })
        assertTrue(bad.errors.any { it.contains("acceptance") })
    }

    @Test
    fun validationExistingRepoMustExistWhenListKnown() {
        val draft = DraftSpec(
            title = "x",
            requirements = listOf("Do it."),
            acceptanceCriteria = listOf("Given a, when b, then c."),
            outOfScope = listOf("Accounts")
        )
        val body = renderIssueBody(draft, "web", "existing", "ghost", "")
        val missing = validateDraft(
            "[beehive] x", body, "web", "existing", "ghost",
            draft, listOf("real-repo")
        )
        assertFalse(missing.ok)
        val unknown = validateDraft(
            "[beehive] x", body, "web", "existing", "ghost",
            draft, null
        )
        assertTrue(unknown.ok)
        assertTrue(unknown.warnings.isNotEmpty())
    }

    @Test
    fun draftSchemaIsWellFormed() {
        val schema = draftSchema()
        assertEquals("object", schema.getString("type"))
        val props = schema.getJSONObject("properties")
        assertTrue(props.has("acceptance_criteria"))
        assertTrue(props.has("destination"))
        // Round-trip through JSONObject to catch invalid structures.
        JSONObject(schema.toString())
    }

    @Test
    fun memoryRecordsAskedAnsweredRejectedAndOpen() {
        val q = StructuredQuestion(
            "controls", "How should it move?",
            listOf(QuestionOption("Follow finger"), QuestionOption("Joystick")),
            recommended = 0
        )
        assertTrue(memoryAsked(listOf(q)).contains("Follow finger"))
        val answered = memoryAnswer(q, "Joystick", false)
        assertTrue(answered.contains("-> Joystick"))
        assertTrue(answered.contains("rejected: Follow finger"))
        val skipped = memoryAnswer(q, "Follow finger", true)
        assertTrue(skipped.contains("skipped"))
        assertTrue(memoryOpen(q).contains("Still open"))
    }

    @Test
    fun duplicateQuestionsAndOptionsAreDropped() {
        val json = """{"questions":[
            {"id":"a","question":"Controls?","options":["Touch","Touch","Keys"],"recommended":0},
            {"id":"b","question":"controls?","options":["Touch","Keys"],"recommended":0},
            {"id":"c","question":"Goal?","options":["Endless","Levels"],"recommended":1}
        ]}"""
        val questions = parseQuestions(json)
        assertEquals(2, questions.size)
        assertEquals(2, questions[0].options.size)
        assertEquals("Goal?", questions[1].question)
    }

    @Test
    fun memoryCapKeepsDecisionsOverChatter() {
        val decision = "Q: Controls? -> Joystick (rejected: Touch)"
        val entries = listOf(decision) +
            (1..200).map { "User said: filler $it " + "x".repeat(60) }
        val capped = capMemory(entries)
        assertTrue(capped.contains(decision))
        assertTrue(capped.sumOf { it.length + 2 } <= MEMORY_MAX_CHARS)
    }

    @Test
    fun draftAndCritiqueSeeMemory() {
        val memory = listOf("Q: Controls? -> Joystick (rejected: Touch)")
        val draft = draftPrompt(
            transcript = "User: a game",
            plan = null,
            constitution = "",
            memory = memory,
            type = "web",
            destinationKind = "new",
            destinationRepo = "app"
        )
        assertTrue(draft.contains("rejected: Touch"))
        assertTrue(draft.contains("never reintroduce"))
        val critique = critiquePrompt(
            transcript = "User: a game",
            memory = memory,
            planContext = "",
            draftJson = "{}"
        )
        assertTrue(critique.contains("disagreeable critic"))
        assertTrue(critique.contains("rejected: Touch"))
    }

    @Test
    fun memoryCapsAndReachesPrompt() {
        val many = (1..200).map { "entry $it " + "x".repeat(80) }
        val capped = capMemory(many)
        assertTrue(capped.size <= MEMORY_MAX_ENTRIES)
        assertTrue(capped.sumOf { it.length + 2 } <= MEMORY_MAX_CHARS)
        assertEquals(many.last(), capped.last())
        val prompt = planningSystemPrompt(
            constitution = "", lessons = emptyList(), plan = null,
            projectContext = "",
            memory = listOf("Q: Controls? -> Joystick")
        )
        assertTrue(prompt.contains("CONVERSATION MEMORY"))
        assertTrue(prompt.contains("Joystick"))
    }
}
