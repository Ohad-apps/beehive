package com.ohadapps.beehive

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.speech.RecognizerIntent
import android.util.Base64
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.expandVertically
import androidx.compose.animation.shrinkVertically
import androidx.compose.animation.slideInVertically
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.key
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.isShiftPressed
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.withTimeout
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.util.Locale
import java.util.UUID

class ChatUiState {
    var chatId by mutableStateOf(UUID.randomUUID().toString())
    val messages = mutableStateListOf<ChatTurn>()
    var input by mutableStateOf("")
    var busy by mutableStateOf(false)
    var busySinceMs by mutableLongStateOf(0L)
    var error by mutableStateOf<String?>(null)
    var waitingText by mutableStateOf<String?>(null)

    // Streaming partial reply (kept if the user presses Stop).
    var streamingContent by mutableStateOf("")
    var streamingReasoning by mutableStateOf("")

    // Structured question cards (Claude-style, one at a time).
    val questions = mutableStateListOf<StructuredQuestion>()
    var questionIndex by mutableIntStateOf(0)
    val answers = mutableStateListOf<Pair<StructuredQuestion, String>>()
    var otherText by mutableStateOf("")

    // Live plan, updated by the bee every turn and editable by the user.
    var plan by mutableStateOf<PlanState?>(null)
    var projectContext by mutableStateOf("")

    // Right panel: "plan" or "draft".
    var rightPanel by mutableStateOf("plan")
    var draftType by mutableStateOf("web") // "web" or "android-apk"
    var draftDestination by mutableStateOf("new") // "new" or "existing"
    var draftRepoName by mutableStateOf("")
    var draftTitle by mutableStateOf("")
    var draftBody by mutableStateOf("")
    var draftSpec by mutableStateOf<DraftSpec?>(null)
    var draftBusy by mutableStateOf(false)
    var draftError by mutableStateOf<String?>(null)
    var draftWarnings by mutableStateOf<List<String>>(emptyList())
    var critiqueNotes by mutableStateOf<List<String>>(emptyList())

    // Rolling deterministic conversation memory (see Plan.kt).
    val memory = mutableStateListOf<String>()

    // Chat, image description and draft generation run in a scope
    // owned by this state (which lives at app level), so switching
    // page or right-panel tab never kills them silently.
    val appScope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    var draftJob: Job? = null
    var draftGeneration = 0
    var draftStage by mutableStateOf<String?>(null)
    var draftStartedMs by mutableLongStateOf(0L)
    var critiqueBusy by mutableStateOf(false)
    var pendingFixNotes by mutableStateOf<List<String>>(emptyList())
    var sentIssue by mutableStateOf<CreatedIssue?>(null)
    var sendingIssue by mutableStateOf(false)

    // Result card after sending.
    var resultStatus by mutableStateOf<HiveStatus?>(null)
    var resultRun by mutableStateOf<WorkflowRun?>(null)
    var chatStatus by mutableStateOf("draft") // draft|building|live|failed
    var showFix by mutableStateOf(false)
    var fixObserved by mutableStateOf("")
    var fixExpected by mutableStateOf("")
    var fixScreenshotNote by mutableStateOf("")
    var fixCount by mutableIntStateOf(0)

    // Composer unified menu (+ attach / voice / actions).
    var showComposerMenu by mutableStateOf(false)
    var recentProjects by mutableStateOf<List<ProjectItem>>(emptyList())

    // Saved chats.
    var showHistory by mutableStateOf(false)
    var history by mutableStateOf<List<SavedChat>>(emptyList())
    var whereLeftOff by mutableStateOf<String?>(null)

    // Image reference waiting for a focus choice.
    var pendingImageBase64 by mutableStateOf<String?>(null)
    var imageFocus by mutableStateOf("all of it: layout, colors, typography")
    var imageBusy by mutableStateOf(false)

    // Last handled "New chat" shortcut signal, so returning to the
    // Chat page does not wipe the conversation a second time.
    var handledNewChatSignal = 0

    // Guards against a cancelled request writing back into the UI.
    var requestGeneration = 0
    var currentJob: Job? = null
    var loadedOnce = false
}

/** Demo seed for emulator screenshots (intent extra "demo"). */
fun seedDemoChat(state: ChatUiState) {
    if (state.messages.isNotEmpty()) return
    state.messages.add(
        ChatTurn("user", "I want a fish growth game for this tablet")
    )
    state.messages.add(
        ChatTurn(
            "assistant",
            "A top-down survival game where your fish eats smaller fish " +
                "and grows through size tiers. A few decisions shape the " +
                "whole build:"
        )
    )
    state.questions.addAll(
        listOf(
            StructuredQuestion(
                id = "controls",
                question = "How should the fish move?",
                options = listOf(
                    QuestionOption(
                        "Follow finger",
                        "Fish swims toward the touch point; simple and precise"
                    ),
                    QuestionOption(
                        "Virtual joystick",
                        "Thumb stick in a corner; classic arcade feel"
                    ),
                    QuestionOption(
                        "Tilt",
                        "Tilt the tablet to steer; fun but tiring"
                    )
                ),
                recommended = 0
            ),
            StructuredQuestion(
                id = "goal",
                question = "Endless survival or levels?",
                options = listOf(
                    QuestionOption(
                        "Endless + high score",
                        "Survive and grow as long as you can"
                    ),
                    QuestionOption(
                        "Levels",
                        "Reach a size target to advance"
                    )
                ),
                recommended = 0
            )
        )
    )
    state.plan = PlanState(
        name = "fish-growth",
        type = "android-apk",
        destinationKind = "new",
        destinationRepo = "fih",
        genre = "game",
        scopeSize = "M",
        summary = "Top-down fish survival: eat smaller fish, grow tiers.",
        coreFeatures = listOf(
            "Fish follows finger, eats smaller fish",
            "12 size tiers with growth thresholds",
            "Hazards: bigger fish and jellyfish",
            "High score saved on device"
        ),
        outOfScope = listOf("Accounts", "Multiplayer", "In-app purchases"),
        later = listOf("Skins", "Daily challenge"),
        design = "Deep sea #0B1D2A, accent #FFC400, flat shapes, radius 8px.",
        acceptanceCriteria = listOf(
            "Given a smaller fish, when the player touches it, then score grows"
        ),
        assumptions = listOf("Landscape only"),
        openQuestions = listOf("Controls", "Endless or levels")
    )
    state.draftType = "android-apk"
    state.draftDestination = "new"
    state.draftRepoName = "fih"
    // Land on question 2 so the Back control is visible in shots.
    if (state.questions.size > 1) {
        state.answers.add(state.questions[0] to "Follow finger")
        state.questionIndex = 1
    }
    state.memory.add(memoryAsked(state.questions))
    state.memory.add(
        memoryAnswer(state.questions[0], "Follow finger", false)
    )
}

/**
 * Demo draft panel for emulator screenshots
 * (intent extra "demo_panel": "draft" or "draft-error").
 */
fun seedDemoDraft(state: ChatUiState, withError: Boolean) {
    seedDemoChat(state)
    state.rightPanel = "draft"
    state.draftTitle = "[beehive] Fish Growth Game"
    state.draftBody = "Type: android-apk\nDestination: new:fih\n\n" +
        "Top-down fish survival: eat smaller fish, grow through " +
        "12 size tiers, avoid bigger fish and jellyfish."
    if (withError) {
        state.critiqueNotes = listOf(
            "Missing: high-score persistence is not stated."
        )
        state.pendingFixNotes = state.critiqueNotes
        state.draftError = "Draft check: add acceptance criteria " +
            "before sending, or press Fix with bee."
    } else {
        state.draftBusy = true
        state.draftStage = "Writing draft"
        state.draftStartedMs = System.currentTimeMillis() - 42_000L
    }
}

@Composable
fun ChatPage(
    store: SecureStore,
    local: LocalStore,
    state: ChatUiState,
    newChatSignal: Int = 0
) {
    val context = LocalContext.current
    val listState = rememberLazyListState()

    fun saveChat() {
        val title = state.plan?.name?.ifBlank { null }
            ?: state.messages.firstOrNull { it.role == "user" }
                ?.content?.take(48)
            ?: "Untitled chat"
        local.saveChat(
            SavedChat(
                id = state.chatId,
                title = title,
                status = state.chatStatus,
                updatedAtMs = System.currentTimeMillis(),
                messages = state.messages.toList(),
                plan = state.plan,
                issueNumber = state.sentIssue?.number ?: 0,
                issueUrl = state.sentIssue?.htmlUrl ?: "",
                repoName = state.draftRepoName,
                acceptanceCriteria = state.draftSpec?.acceptanceCriteria
                    ?: state.plan?.acceptanceCriteria ?: emptyList(),
                summaryLine = state.plan?.summary ?: "",
                memory = capMemory(state.memory)
            )
        )
        state.history = local.listChats()
    }

    LaunchedEffect(Unit) {
        if (!state.loadedOnce) {
            state.loadedOnce = true
            state.history = local.listChats()
        }
        // Recent projects for the home stage (status chips).
        try {
            Api.fetchProjects()?.let { state.recentProjects = it }
        } catch (ignored: Exception) {
            // Home still works without the project list.
        }
    }

    // Auto-scroll only when already at the bottom.
    LaunchedEffect(
        state.messages.size,
        state.streamingContent.length / 160,
        state.busy,
        state.sentIssue
    ) {
        val count = state.messages.size +
            if (state.busy || state.sentIssue != null) 1 else 0
        if (count > 0 && !listState.canScrollForward) {
            listState.animateScrollToItem(count - 1)
        }
    }

    fun recordMemory(entry: String) {
        if (entry.isBlank() || state.memory.lastOrNull() == entry) return
        state.memory.add(entry)
        val capped = capMemory(state.memory)
        if (capped.size != state.memory.size) {
            state.memory.clear()
            state.memory.addAll(capped)
        }
    }

    fun applyPlan(plan: PlanState?) {
        if (plan == null) return
        state.plan = plan
        if (plan.type in listOf("web", "android-apk")) {
            state.draftType = plan.type
        }
        if (plan.destinationKind in listOf("new", "existing")) {
            state.draftDestination = plan.destinationKind
        }
        if (plan.destinationRepo.isNotBlank()) {
            state.draftRepoName = plan.destinationRepo
        }
    }

    fun finishAssistantReply(rawContent: String, reasoning: String?) {
        val parsed = parsePlanningReply(rawContent)
        val visible = parsed.visibleText.ifBlank {
            "(The planning bee sent questions below.)"
        }
        state.messages.add(ChatTurn("assistant", visible, reasoning))
        val planBefore = state.plan
        applyPlan(parsed.plan)
        parsed.plan?.let { plan ->
            if (!plan.isEmpty() &&
                (plan.name != planBefore?.name ||
                    plan.summary != planBefore?.summary ||
                    plan.coreFeatures != planBefore?.coreFeatures)
            ) {
                recordMemory(
                    "Plan now: ${plan.name.ifBlank { "unnamed" }} - " +
                        plan.summary +
                        if (plan.coreFeatures.isNotEmpty()) {
                            " Features: " +
                                plan.coreFeatures.joinToString("; ")
                        } else {
                            ""
                        }
                )
            }
        }
        if (parsed.questions.isNotEmpty()) {
            recordMemory(memoryAsked(parsed.questions))
            state.questions.clear()
            state.questions.addAll(parsed.questions)
            state.questionIndex = 0
            state.answers.clear()
            state.otherText = ""
        }
        saveChat()
    }

    fun requestReply() {
        val apiKey = try {
            store.getNvidiaKey()
        } catch (e: Exception) {
            state.error = "Could not read the saved NVIDIA key: ${e.message}"
            return
        }
        if (apiKey.isBlank()) {
            state.error = "Add your NVIDIA API key in Settings first."
            return
        }
        state.busy = true
        state.busySinceMs = System.currentTimeMillis()
        state.error = null
        state.waitingText = null
        state.streamingContent = ""
        state.streamingReasoning = ""
        val generation = ++state.requestGeneration
        val system = planningSystemPrompt(
            constitution = local.getConstitution(),
            lessons = local.listLessons().map { "${it.project}: ${it.lesson}" },
            plan = state.plan,
            projectContext = state.projectContext,
            memory = state.memory.toList()
        )
        val history = listOf(ChatTurn("system", system)) +
            state.messages.takeLast(40)
        var contentSoFar = ""
        var reasoningSoFar = ""
        var lastFlushMs = 0L
        state.currentJob = state.appScope.launch {
            try {
                val reply = Api.chatStream(
                    apiKey = apiKey,
                    messages = history,
                    temperature = 0.8,
                    thinking = ThinkingMode.LOW,
                    onWaiting = { waiting ->
                        if (generation == state.requestGeneration) {
                            state.waitingText = waiting
                        }
                    }
                ) { contentDelta, reasoningDelta ->
                    contentSoFar += contentDelta
                    reasoningSoFar += reasoningDelta
                    val now = System.currentTimeMillis()
                    if (now - lastFlushMs >= 100 &&
                        generation == state.requestGeneration
                    ) {
                        lastFlushMs = now
                        state.streamingContent = contentSoFar
                        state.streamingReasoning = reasoningSoFar
                    }
                }
                if (generation == state.requestGeneration) {
                    finishAssistantReply(reply.content, reply.reasoning)
                }
            } catch (e: CancellationException) {
                // Stop increments the generation first and keeps the
                // partial itself. Any other cancellation keeps the
                // partial here and says so, never silently.
                if (generation == state.requestGeneration) {
                    if (contentSoFar.isNotBlank()) {
                        finishAssistantReply(
                            contentSoFar, reasoningSoFar.ifBlank { null }
                        )
                    }
                    state.error = "Reply interrupted; " +
                        "the partial answer was kept."
                }
            } catch (e: Exception) {
                if (generation == state.requestGeneration) {
                    if (contentSoFar.isNotBlank()) {
                        finishAssistantReply(
                            contentSoFar, reasoningSoFar.ifBlank { null }
                        )
                    }
                    state.error = e.message ?: "Chat request failed."
                }
            } finally {
                if (generation == state.requestGeneration) {
                    state.busy = false
                    state.waitingText = null
                    state.streamingContent = ""
                    state.streamingReasoning = ""
                }
            }
        }
    }

    fun sendUserText(text: String) {
        val clean = text.trim()
        if (clean.isEmpty() || state.busy) return
        if (state.questions.isNotEmpty()) {
            // Free text instead of finishing the cards: record what
            // was answered and what stays open, then clear cards.
            for (i in state.questions.indices) {
                if (i >= state.answers.size) {
                    recordMemory(memoryOpen(state.questions[i]))
                }
            }
            state.questions.clear()
            state.questionIndex = 0
            state.answers.clear()
            state.otherText = ""
        }
        if (!clean.startsWith("My answers:")) {
            recordMemory("User said: " + clean.take(240))
        }
        state.messages.add(ChatTurn("user", clean))
        state.whereLeftOff = null
        saveChat()
        requestReply()
    }

    fun sendInput() {
        val text = state.input.trim()
        if (text.isEmpty() || state.busy) return
        state.input = ""
        sendUserText(text)
    }

    fun cancelRequest() {
        state.requestGeneration++
        Api.cancelActiveStream()
        state.currentJob?.cancel()
        state.currentJob = null
        if (state.streamingContent.isNotBlank()) {
            finishAssistantReply(
                state.streamingContent,
                state.streamingReasoning.ifBlank { null }
            )
        }
        state.streamingContent = ""
        state.streamingReasoning = ""
        state.busy = false
        state.waitingText = null
    }

    fun newChat() {
        if (state.busy) cancelRequest()
        saveChat()
        state.chatId = UUID.randomUUID().toString()
        state.messages.clear()
        state.memory.clear()
        state.input = ""
        state.error = null
        state.questions.clear()
        state.questionIndex = 0
        state.answers.clear()
        state.plan = null
        state.projectContext = ""
        state.rightPanel = "plan"
        state.draftTitle = ""
        state.draftBody = ""
        state.draftSpec = null
        state.draftError = null
        state.draftWarnings = emptyList()
        state.critiqueNotes = emptyList()
        state.sentIssue = null
        state.resultStatus = null
        state.resultRun = null
        state.chatStatus = "draft"
        state.showFix = false
        state.fixCount = 0
        state.whereLeftOff = null
        state.pendingImageBase64 = null
    }

    fun openSavedChat(chat: SavedChat) {
        if (state.busy) cancelRequest()
        saveChat()
        state.chatId = chat.id
        state.messages.clear()
        state.messages.addAll(chat.messages)
        state.memory.clear()
        state.memory.addAll(capMemory(chat.memory))
        state.plan = chat.plan
        state.chatStatus = chat.status
        state.sentIssue = if (chat.issueNumber > 0) {
            CreatedIssue(chat.issueNumber, chat.issueUrl)
        } else {
            null
        }
        state.draftRepoName = chat.repoName
        state.questions.clear()
        state.answers.clear()
        state.showHistory = false
        state.whereLeftOff = "Where we left off: ${chat.status}" +
            if (chat.summaryLine.isNotBlank()) {
                " - ${chat.summaryLine}"
            } else {
                " - ${chat.title}"
            }
    }

    // App shortcut "New chat".
    LaunchedEffect(newChatSignal) {
        if (newChatSignal > 0 &&
            newChatSignal != state.handledNewChatSignal
        ) {
            state.handledNewChatSignal = newChatSignal
            newChat()
        }
    }

    fun previousQuestion() {
        if (state.questionIndex <= 0) return
        state.questionIndex--
        val previous = state.answers.getOrNull(state.questionIndex)
        val question = state.questions.getOrNull(state.questionIndex)
        // Restore free text so it can be edited, not retyped.
        state.otherText = if (previous != null && question != null &&
            previous.second != SKIP_ANSWER &&
            question.options.none { it.label == previous.second }
        ) {
            previous.second
        } else {
            ""
        }
    }

    fun answerQuestion(answer: String) {
        val question = state.questions.getOrNull(state.questionIndex)
            ?: return
        val resolved = if (answer == SKIP_ANSWER) {
            question.options[question.recommended].label
        } else {
            answer
        }
        val existing = state.answers.getOrNull(state.questionIndex)
        if (existing != null) {
            // Revisiting via Back: replace this and later answers.
            while (state.answers.size > state.questionIndex) {
                state.answers.removeAt(state.answers.lastIndex)
            }
            if (existing.second != answer) {
                recordMemory(
                    "Corrected answer: ${question.question} -> " +
                        (if (answer == SKIP_ANSWER) {
                            "skipped; bee pick: $resolved"
                        } else {
                            answer
                        }) +
                        " (was: " +
                        (if (existing.second == SKIP_ANSWER) {
                            "skipped"
                        } else {
                            existing.second
                        }) + ")"
                )
            }
        } else {
            recordMemory(
                memoryAnswer(question, resolved, answer == SKIP_ANSWER)
            )
        }
        state.answers.add(question to answer)
        state.otherText = ""
        saveChat()
        if (state.questionIndex < state.questions.size - 1) {
            state.questionIndex++
            return
        }
        // All answered: send together in one call. Skips become assumptions.
        val lines = state.answers.map { (q, a) ->
            if (a == SKIP_ANSWER) {
                val pick = q.options[q.recommended].label
                "- ${q.question} -> Skipped; use your pick: $pick " +
                    "(record as assumption)"
            } else {
                "- ${q.question} -> $a"
            }
        }
        state.questions.clear()
        state.questionIndex = 0
        state.answers.clear()
        sendUserText("My answers:\n" + lines.joinToString("\n"))
    }

    // ------------------------------------------------------------ voice input
    val voiceLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            val heard = result.data
                ?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)
                ?.firstOrNull()?.trim().orEmpty()
            if (heard.isNotBlank()) {
                state.input = (state.input.trim() + " " + heard).trim()
            }
        }
    }
    fun startVoice() {
        val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(
                RecognizerIntent.EXTRA_LANGUAGE_MODEL,
                RecognizerIntent.LANGUAGE_MODEL_FREE_FORM
            )
            putExtra(RecognizerIntent.EXTRA_LANGUAGE, "he-IL")
            putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
            putExtra(RecognizerIntent.EXTRA_PROMPT, "Describe the app...")
        }
        try {
            voiceLauncher.launch(intent)
        } catch (e: Exception) {
            state.error = "Voice input is not available on this tablet: " +
                (e.message ?: "no recognizer")
        }
    }
    val micPermissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        if (granted) {
            startVoice()
        } else {
            state.error = "Microphone permission denied; voice input is off."
        }
    }

    // ------------------------------------------------------------ image input
    val imageLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.GetContent()
    ) { uri: Uri? ->
        if (uri == null) return@rememberLauncherForActivityResult
        state.appScope.launch {
            try {
                val base64 = withContext(Dispatchers.IO) {
                    encodeImageForVision(context, uri)
                }
                if (base64 == null) {
                    state.error = "Could not read that image."
                } else {
                    state.pendingImageBase64 = base64
                    state.error = null
                }
            } catch (e: Exception) {
                state.error = "Could not read that image: ${e.message}"
            }
        }
    }

    fun describePendingImage() {
        val base64 = state.pendingImageBase64 ?: return
        val apiKey = try {
            store.getNvidiaKey()
        } catch (e: Exception) {
            ""
        }
        if (apiKey.isBlank()) {
            state.error = "Add your NVIDIA API key in Settings first."
            return
        }
        state.imageBusy = true
        state.error = null
        state.appScope.launch {
            try {
                val description = Api.describeImage(
                    apiKey = apiKey,
                    jpegBase64 = base64,
                    focus = state.imageFocus,
                    onWaiting = { state.waitingText = it }
                )
                state.pendingImageBase64 = null
                sendUserText(
                    "Image reference attached. Take from it: " +
                        "${state.imageFocus}.\n\nVision description:\n" +
                        description +
                        "\n\nFold this into the plan design tokens."
                )
            } catch (e: CancellationException) {
                state.error = "Image description interrupted; " +
                    "the image is still attached."
            } catch (e: Exception) {
                state.error = e.message ?: "Image description failed."
            } finally {
                state.imageBusy = false
                state.waitingText = null
            }
        }
    }

    // ------------------------------------------------------- result polling
    LaunchedEffect(state.sentIssue?.number) {
        val issue = state.sentIssue ?: return@LaunchedEffect
        while (true) {
            try {
                val token = try {
                    store.getGithubToken()
                } catch (e: Exception) {
                    ""
                }
                val status = Api.fetchStatus()
                if (status != null && status.issueNumber == issue.number) {
                    state.resultStatus = status
                    val result = status.result.lowercase()
                    val newStatus = when {
                        result.contains("published") ||
                            result.contains("success") -> "live"
                        result.contains("fail") || result.contains("error") ->
                            "failed"
                        else -> "building"
                    }
                    if (newStatus != state.chatStatus) {
                        state.chatStatus = newStatus
                        if (newStatus == "live" || newStatus == "failed") {
                            val repo = state.draftRepoName.ifBlank {
                                status.destination.substringAfter(":", "")
                            }
                            if (repo.isNotBlank()) {
                                local.addLesson(
                                    repo,
                                    "Build ${status.result}; judge: " +
                                        status.judge.ifBlank {
                                            "unjudged or not reported"
                                        }.take(160)
                                )
                            }
                        }
                        saveChat()
                    }
                    if (newStatus == "live" || newStatus == "failed") break
                }
                state.resultRun = Api.latestRun(token)
            } catch (e: CancellationException) {
                throw e
            } catch (ignored: Exception) {
                // Polling errors stay quiet; Live page shows details.
            }
            delay(15_000)
        }
    }

    Row(modifier = Modifier.fillMaxSize()) {
        if (state.showHistory) {
            HistoryPanel(
                chats = state.history,
                currentId = state.chatId,
                onOpen = { openSavedChat(it) },
                onDelete = { chat ->
                    local.deleteChat(chat.id)
                    state.history = local.listChats()
                },
                onClose = { state.showHistory = false }
            )
            Spacer(Modifier.width(14.dp))
        }

        Column(
            modifier = Modifier
                .weight(1f)
                .fillMaxHeight()
                .imePadding()
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = state.plan?.name?.ifBlank { null }
                            ?: if (state.messages.isEmpty()) {
                                ""
                            } else {
                                "New build"
                            },
                        color = BeeMuted,
                        fontSize = 14.sp,
                        fontWeight = FontWeight.SemiBold
                    )
                }
                GhostButton(text = "Chats") {
                    state.history = local.listChats()
                    state.showHistory = !state.showHistory
                }
                Spacer(Modifier.width(8.dp))
                GhostButton(text = "New chat", onClick = { newChat() })
                if (state.messages.isNotEmpty()) {
                    Spacer(Modifier.width(8.dp))
                    BeeButton(text = "Draft issue") {
                        state.rightPanel = "draft"
                    }
                }
            }
            Spacer(Modifier.height(8.dp))

            state.whereLeftOff?.let { line ->
                Column(modifier = Modifier.fillMaxWidth()) {
                    Text(line, color = BeeMuted, fontSize = 14.sp)
                    Spacer(Modifier.height(8.dp))
                    Row {
                        ChoiceChip("Continue planning", false) {
                            state.whereLeftOff = null
                            sendUserText(
                                "Continue planning from where we left off. " +
                                    "Ask about what still matters."
                            )
                        }
                        Spacer(Modifier.width(8.dp))
                        ChoiceChip("Draft issue now", false) {
                            state.whereLeftOff = null
                            state.rightPanel = "draft"
                        }
                    }
                }
                Spacer(Modifier.height(12.dp))
            }

            Box(modifier = Modifier.weight(1f).fillMaxWidth()) {
                if (state.messages.isEmpty() && !state.busy) {
                    EmptyChat(
                        onPick = { state.input = it },
                        recentProjects = state.recentProjects,
                        recentChats = state.history,
                        onOpenChat = { openSavedChat(it) }
                    )
                } else {
                    LazyColumn(
                        state = listState,
                        modifier = Modifier.fillMaxSize(),
                        verticalArrangement = Arrangement.spacedBy(12.dp)
                    ) {
                        items(state.messages) { turn -> MessageBubble(turn) }
                        if (state.busy) {
                            item {
                                StreamingBubble(
                                    content = state.streamingContent,
                                    reasoning = state.streamingReasoning,
                                    sinceMs = state.busySinceMs,
                                    waitingText = state.waitingText
                                )
                            }
                        }
                        if (state.sentIssue != null) {
                            item {
                                ResultCard(
                                    state = state,
                                    onOpenUrl = { openUrl(context, it) },
                                    onWorks = {
                                        state.chatStatus = "live"
                                        val repo = state.draftRepoName
                                        if (repo.isNotBlank()) {
                                            local.addLesson(
                                                repo,
                                                "User confirmed it works " +
                                                    "on the tablet."
                                            )
                                        }
                                        saveChat()
                                    },
                                    onFixDraft = { state.rightPanel = "draft" },
                                    onNextFeature = {
                                        val repo = state.draftRepoName
                                        val criteria = state.draftSpec
                                            ?.acceptanceCriteria
                                            ?: state.plan
                                                ?.acceptanceCriteria
                                            ?: emptyList()
                                        newChat()
                                        state.projectContext =
                                            "Existing project repo: $repo. " +
                                                "Plan the next feature " +
                                                "for it. Destination is " +
                                                "existing:$repo. Must not " +
                                                "break: " +
                                                criteria.joinToString("; ")
                                        state.draftDestination = "existing"
                                        state.draftRepoName = repo
                                        state.input =
                                            "Next feature for $repo: "
                                    }
                                )
                            }
                        }
                    }
                }
            }

            if (state.questions.isNotEmpty() && !state.busy) {
                Spacer(Modifier.height(12.dp))
                key(
                    state.questionIndex,
                    state.questions[state.questionIndex].question
                ) {
                    QuestionCard(
                        question = state.questions[state.questionIndex],
                        index = state.questionIndex,
                        total = state.questions.size,
                        otherText = state.otherText,
                        previousAnswer = state.answers
                            .getOrNull(state.questionIndex)?.second,
                        onOtherChange = { state.otherText = it },
                        onAnswer = { answerQuestion(it) },
                        onBack = { previousQuestion() }
                    )
                }
            }

            if (state.pendingImageBase64 != null) {
                Spacer(Modifier.height(12.dp))
                Column(modifier = Modifier.fillMaxWidth()) {
                    Text(
                        "Image attached. What should the bees take from it?",
                        color = BeeText,
                        fontSize = 15.sp,
                        fontWeight = FontWeight.Bold
                    )
                    Spacer(Modifier.height(8.dp))
                    Row {
                        for ((label, focus) in IMAGE_FOCUS_OPTIONS) {
                            ChoiceChip(
                                label = label,
                                selected = state.imageFocus == focus
                            ) { state.imageFocus = focus }
                            Spacer(Modifier.width(8.dp))
                        }
                    }
                    Spacer(Modifier.height(10.dp))
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        BeeButton(
                            text = if (state.imageBusy) {
                                "Describing..."
                            } else {
                                "Describe and use"
                            },
                            enabled = !state.imageBusy && !state.busy
                        ) { describePendingImage() }
                        Spacer(Modifier.width(8.dp))
                        GhostButton(text = "Remove") {
                            state.pendingImageBase64 = null
                        }
                        if (state.imageBusy) {
                            Spacer(Modifier.width(10.dp))
                            CircularProgressIndicator(
                                color = BeeYellow,
                                modifier = Modifier.size(18.dp),
                                strokeWidth = 2.dp
                            )
                        }
                    }
                }
            }

            state.error?.let { message ->
                Spacer(Modifier.height(10.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(modifier = Modifier.weight(1f)) { ErrorText(message) }
                    if (!state.busy &&
                        state.messages.lastOrNull()?.role == "user"
                    ) {
                        Spacer(Modifier.width(10.dp))
                        GhostButton(text = "Retry") { requestReply() }
                    }
                }
            }
            if (!state.busy && state.waitingText != null) {
                Spacer(Modifier.height(8.dp))
                Text(state.waitingText ?: "", color = BeeYellow, fontSize = 14.sp)
            }

            // Unified + menu: attach, voice and planning actions
            // live inside the composer, Gemini-style.
            AnimatedVisibility(
                visible = state.showComposerMenu,
                enter = fadeIn(tween(180)) + expandVertically(tween(180)),
                exit = shrinkVertically(tween(150))
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(top = 10.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    ChoiceChip("Attach image", false) {
                        state.showComposerMenu = false
                        imageLauncher.launch("image/*")
                    }
                    ChoiceChip("Voice", false) {
                        state.showComposerMenu = false
                        val granted = ContextCompat.checkSelfPermission(
                            context, Manifest.permission.RECORD_AUDIO
                        ) == PackageManager.PERMISSION_GRANTED
                        if (granted) {
                            startVoice()
                        } else {
                            micPermissionLauncher.launch(
                                Manifest.permission.RECORD_AUDIO
                            )
                        }
                    }
                    if (state.messages.isNotEmpty()) {
                        ChoiceChip("Ask me more", false) {
                            state.showComposerMenu = false
                            if (!state.busy) {
                                sendUserText(
                                    "Ask me more questions about the " +
                                        "decisions that still matter. " +
                                        "Use question cards."
                                )
                            }
                        }
                        ChoiceChip("Refine", false) {
                            state.showComposerMenu = false
                            if (!state.busy) {
                                sendUserText(
                                    "Refine the plan: tighten scope to " +
                                        "one vertical slice, sharpen " +
                                        "numbers and acceptance criteria, " +
                                        "and ask only about real forks " +
                                        "that remain."
                                )
                            }
                        }
                        ChoiceChip("Draft now", false) {
                            state.showComposerMenu = false
                            state.rightPanel = "draft"
                        }
                    }
                }
            }

            Spacer(Modifier.height(12.dp))
            // Floating pill composer. Send becomes Stop while the
            // bee is streaming; the partial reply is kept.
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(BeePanelAlt, RoundedCornerShape(28.dp))
                    .padding(horizontal = 8.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                ComposerIconButton(
                    glyph = "+",
                    description = "Attach, voice and actions",
                    selected = state.showComposerMenu
                ) { state.showComposerMenu = !state.showComposerMenu }
                TextField(
                    value = state.input,
                    onValueChange = { state.input = it },
                    modifier = Modifier
                        .weight(1f)
                        .onPreviewKeyEvent { event ->
                            if (event.key == Key.Enter &&
                                event.type == KeyEventType.KeyDown &&
                                !event.isShiftPressed
                            ) {
                                sendInput()
                                true
                            } else {
                                false
                            }
                        },
                    placeholder = {
                        Text(
                            "Describe the app you want the bees to build...",
                            color = BeeMuted
                        )
                    },
                    minLines = 1,
                    maxLines = 5,
                    colors = TextFieldDefaults.colors(
                        focusedContainerColor = Color.Transparent,
                        unfocusedContainerColor = Color.Transparent,
                        disabledContainerColor = Color.Transparent,
                        focusedIndicatorColor = Color.Transparent,
                        unfocusedIndicatorColor = Color.Transparent,
                        focusedTextColor = BeeText,
                        unfocusedTextColor = BeeText,
                        cursorColor = BeeYellow
                    )
                )
                ComposerIconButton(
                    glyph = "Mic",
                    description = "Voice input",
                    selected = false
                ) {
                    val granted = ContextCompat.checkSelfPermission(
                        context, Manifest.permission.RECORD_AUDIO
                    ) == PackageManager.PERMISSION_GRANTED
                    if (granted) {
                        startVoice()
                    } else {
                        micPermissionLauncher.launch(
                            Manifest.permission.RECORD_AUDIO
                        )
                    }
                }
                Spacer(Modifier.width(4.dp))
                if (state.busy) {
                    ComposerIconButton(
                        glyph = "\u25A0",
                        description = "Stop",
                        selected = false,
                        filled = true,
                        filledColor = BeeRed
                    ) { cancelRequest() }
                } else {
                    ComposerIconButton(
                        glyph = "\u2191",
                        description = "Send",
                        selected = false,
                        filled = state.input.isNotBlank(),
                        filledColor = BeeYellow,
                        enabled = state.input.isNotBlank()
                    ) { sendInput() }
                }
            }
        }

        // Landscape split: chat left, live plan / draft right.
        // On the empty home stage the panel stays away so the
        // greeting owns the screen.
        if (state.messages.isNotEmpty() || state.plan != null ||
            state.rightPanel == "draft" && state.draftBody.isNotBlank()
        ) {
        Spacer(Modifier.width(20.dp))
        Column(
            modifier = Modifier
                .width(430.dp)
                .fillMaxHeight()
        ) {
            Row {
                ChoiceChip(
                    label = "Live plan",
                    selected = state.rightPanel == "plan"
                ) { state.rightPanel = "plan" }
                Spacer(Modifier.width(8.dp))
                ChoiceChip(
                    label = "Issue draft",
                    selected = state.rightPanel == "draft"
                ) { state.rightPanel = "draft" }
            }
            Spacer(Modifier.height(12.dp))
            if (state.rightPanel == "plan") {
                PlanPanel(state = state, onEdited = { saveChat() })
            } else {
                DraftPanel(
                    store = store,
                    local = local,
                    state = state,
                    onOpenUrl = { url -> openUrl(context, url) },
                    onSent = { saveChat() }
                )
            }
        }
        }
    }
}

@Composable
private fun ComposerIconButton(
    glyph: String,
    description: String,
    selected: Boolean,
    filled: Boolean = false,
    filledColor: Color = BeeYellow,
    enabled: Boolean = true,
    onClick: () -> Unit
) {
    val haptics = LocalHapticFeedback.current
    Box(
        modifier = Modifier
            .size(48.dp)
            .background(
                when {
                    filled -> filledColor
                    selected -> BeePanel
                    else -> Color.Transparent
                },
                CircleShape
            )
            .semantics { contentDescription = description }
            .clickable(role = Role.Button, enabled = enabled) {
                haptics.performHapticFeedback(
                    HapticFeedbackType.TextHandleMove
                )
                onClick()
            },
        contentAlignment = Alignment.Center
    ) {
        if (glyph == "Mic") {
            val micColor = if (selected) BeeYellow else BeeText
            Canvas(modifier = Modifier.size(22.dp)) {
                val w = size.width
                val h = size.height
                // Capsule body, cradle arc and stem: a plain mic.
                drawRoundRect(
                    color = micColor,
                    topLeft = androidx.compose.ui.geometry.Offset(
                        w * 0.38f, h * 0.08f
                    ),
                    size = androidx.compose.ui.geometry.Size(
                        w * 0.24f, h * 0.46f
                    ),
                    cornerRadius = androidx.compose.ui.geometry
                        .CornerRadius(w * 0.12f, w * 0.12f)
                )
                drawArc(
                    color = micColor,
                    startAngle = 0f,
                    sweepAngle = 180f,
                    useCenter = false,
                    topLeft = androidx.compose.ui.geometry.Offset(
                        w * 0.22f, h * 0.28f
                    ),
                    size = androidx.compose.ui.geometry.Size(
                        w * 0.56f, h * 0.48f
                    ),
                    style = androidx.compose.ui.graphics.drawscope
                        .Stroke(width = 2.2f)
                )
                drawLine(
                    color = micColor,
                    start = androidx.compose.ui.geometry.Offset(
                        w * 0.5f, h * 0.76f
                    ),
                    end = androidx.compose.ui.geometry.Offset(
                        w * 0.5f, h * 0.94f
                    ),
                    strokeWidth = 2.2f
                )
            }
        } else {
            Text(
                text = glyph,
                color = when {
                    filled -> BeeOnYellow
                    !enabled -> BeeMuted
                    selected -> BeeYellow
                    else -> BeeText
                },
                fontSize = 20.sp,
                fontWeight = FontWeight.Bold
            )
        }
    }
}

private const val SKIP_ANSWER = "__skip__"

private val IMAGE_FOCUS_OPTIONS = listOf(
    "Layout" to "layout and structure only",
    "Colors" to "colors and palette only",
    "Typography" to "typography only",
    "All" to "all of it: layout, colors, typography"
)

private fun encodeImageForVision(
    context: android.content.Context,
    uri: Uri
): String? {
    val input = context.contentResolver.openInputStream(uri) ?: return null
    val bitmap = input.use { BitmapFactory.decodeStream(it) } ?: return null
    val maxSide = 1024
    val scale = minOf(
        1f,
        maxSide.toFloat() / maxOf(bitmap.width, bitmap.height).toFloat()
    )
    val scaled = if (scale < 1f) {
        Bitmap.createScaledBitmap(
            bitmap,
            (bitmap.width * scale).toInt().coerceAtLeast(1),
            (bitmap.height * scale).toInt().coerceAtLeast(1),
            true
        )
    } else {
        bitmap
    }
    val out = ByteArrayOutputStream()
    scaled.compress(Bitmap.CompressFormat.JPEG, 82, out)
    return Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
}

@Composable
private fun HistoryPanel(
    chats: List<SavedChat>,
    currentId: String,
    onOpen: (SavedChat) -> Unit,
    onDelete: (SavedChat) -> Unit,
    onClose: () -> Unit
) {
    var query by remember { mutableStateOf("") }
    val visible = chats.filter {
        query.isBlank() ||
            it.title.contains(query, ignoreCase = true) ||
            it.summaryLine.contains(query, ignoreCase = true) ||
            it.status.contains(query, ignoreCase = true)
    }
    Column(
        modifier = Modifier
            .width(320.dp)
            .fillMaxHeight()
            .background(BeePanel, RoundedCornerShape(24.dp))
            .padding(18.dp)
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                "Chats",
                color = BeeText,
                fontSize = 19.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.weight(1f)
            )
            GhostButton(text = "Close", onClick = onClose)
        }
        Spacer(Modifier.height(12.dp))
        if (chats.isEmpty()) {
            Text(
                "No saved chats yet. Chats save automatically.",
                color = BeeMuted,
                fontSize = 14.sp
            )
        } else if (visible.isEmpty()) {
            Text(
                "No chats match \"$query\".",
                color = BeeMuted,
                fontSize = 14.sp
            )
        }
        LazyColumn(
            modifier = Modifier.weight(1f),
            verticalArrangement = Arrangement.spacedBy(4.dp)
        ) {
            items(visible) { chat ->
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .background(
                            if (chat.id == currentId) {
                                BeePanelAlt
                            } else {
                                Color.Transparent
                            },
                            RoundedCornerShape(16.dp)
                        )
                        .heightIn(min = 48.dp)
                        .semantics {
                            contentDescription =
                                "Open saved chat ${chat.title}, ${chat.status}"
                        }
                        .clickable(role = Role.Button) { onOpen(chat) }
                        .padding(horizontal = 14.dp, vertical = 10.dp)
                ) {
                    Text(
                        chat.title,
                        color = BeeText,
                        fontSize = 15.sp,
                        fontWeight = FontWeight.SemiBold,
                        maxLines = 2
                    )
                    if (chat.summaryLine.isNotBlank()) {
                        Spacer(Modifier.height(2.dp))
                        Text(
                            chat.summaryLine,
                            color = BeeMuted,
                            fontSize = 13.sp,
                            maxLines = 2,
                            lineHeight = 17.sp
                        )
                    }
                    Spacer(Modifier.height(6.dp))
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        StatusChip(chat.status)
                        Spacer(Modifier.weight(1f))
                        Text(
                            "Delete",
                            color = BeeRed,
                            fontSize = 12.sp,
                            modifier = Modifier
                                .heightIn(min = 48.dp)
                                .semantics {
                                    contentDescription =
                                        "Delete saved chat ${chat.title}"
                                }
                                .clickable(role = Role.Button) {
                                    onDelete(chat)
                                }
                                .padding(horizontal = 10.dp, vertical = 14.dp)
                        )
                    }
                }
            }
        }
        Spacer(Modifier.height(12.dp))
        // Search at the bottom, thumb reach (Gemini/Claude drawer).
        OutlinedTextField(
            value = query,
            onValueChange = { query = it },
            placeholder = { Text("Search chats", color = BeeMuted) },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
            colors = beeTextFieldColors(),
            shape = RoundedCornerShape(999.dp)
        )
    }
}

@Composable
fun StatusChip(status: String) {
    val label = when (status.lowercase(Locale.US)) {
        "live", "published", "success" -> "Published"
        "building" -> "Building"
        "failed" -> "Failed"
        "unjudged" -> "Unjudged"
        else -> "Draft"
    }
    val color = when (label) {
        "Published" -> BeeGreen
        "Building", "Unjudged" -> BeeYellow
        "Failed" -> BeeRed
        else -> BeeMuted
    }
    Box(
        modifier = Modifier
            .background(BeePanelAlt, RoundedCornerShape(999.dp))
            .padding(horizontal = 10.dp, vertical = 4.dp)
            .semantics { contentDescription = "Status: $label" }
    ) {
        Text(
            text = label,
            color = color,
            fontSize = 11.sp,
            fontWeight = FontWeight.Bold
        )
    }
}

@Composable
private fun EmptyChat(
    onPick: (String) -> Unit,
    recentProjects: List<ProjectItem> = emptyList(),
    recentChats: List<SavedChat> = emptyList(),
    onOpenChat: (SavedChat) -> Unit = {}
) {
    var visible by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { visible = true }
    AnimatedVisibility(
        visible = visible,
        enter = fadeIn(tween(420)) +
            slideInVertically(tween(420)) { it / 14 }
    ) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 48.dp, vertical = 24.dp),
            verticalArrangement = Arrangement.Center,
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            HexagonLogo(modifier = Modifier.size(44.dp))
            Spacer(Modifier.height(22.dp))
            Text(
                text = "What should we build?",
                color = BeeText,
                fontSize = 42.sp,
                lineHeight = 50.sp,
                fontWeight = FontWeight.Normal,
                modifier = Modifier.semantics {
                    contentDescription = "What should we build?"
                }
            )
            Spacer(Modifier.height(12.dp))
            Text(
                text = "Describe an idea. The planning bee asks a few " +
                    "tappable questions, the live plan fills in beside " +
                    "the chat, and nothing is sent until you approve " +
                    "the draft.",
                color = BeeMuted,
                fontSize = 15.sp,
                lineHeight = 22.sp,
                modifier = Modifier.widthIn(max = 640.dp)
            )
            Spacer(Modifier.height(30.dp))
            // Starter cards fill the composer; they never send.
            val starters = listOf(
                "A game" to "Plan a game where ",
                "A tool" to "I want a small web tool that ",
                "Fix a project" to
                    "I want to fix or extend an existing project: ",
                "Surprise me" to
                    "Surprise me with a small build that fits my " +
                    "taste. Offer 3 ideas as question cards."
            )
            Row(
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                modifier = Modifier.widthIn(max = 880.dp)
            ) {
                for ((label, fill) in starters) {
                    Column(
                        modifier = Modifier
                            .weight(1f)
                            .heightIn(min = 96.dp)
                            .background(
                                BeePanel, RoundedCornerShape(20.dp)
                            )
                            .semantics {
                                contentDescription =
                                    "Starter: $label. Fills the composer."
                            }
                            .clickable(role = Role.Button) { onPick(fill) }
                            .padding(16.dp)
                    ) {
                        Box(
                            modifier = Modifier
                                .size(8.dp)
                                .background(BeeYellow, CircleShape)
                        )
                        Spacer(Modifier.height(14.dp))
                        Text(
                            text = label,
                            color = BeeText,
                            fontSize = 16.sp,
                            fontWeight = FontWeight.SemiBold
                        )
                    }
                }
            }
            if (recentProjects.isNotEmpty() || recentChats.isNotEmpty()) {
                Spacer(Modifier.height(34.dp))
                Column(modifier = Modifier.widthIn(max = 880.dp)) {
                    Text(
                        text = "Recent",
                        color = BeeMuted,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Bold
                    )
                    Spacer(Modifier.height(10.dp))
                    for (project in recentProjects.take(3)) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(vertical = 5.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Text(
                                text = project.name,
                                color = BeeText,
                                fontSize = 15.sp,
                                modifier = Modifier.weight(1f)
                            )
                            StatusChip(
                                if (project.unjudged) {
                                    "unjudged"
                                } else {
                                    "published"
                                }
                            )
                        }
                    }
                    for (chat in recentChats.take(3)) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .heightIn(min = 48.dp)
                                .semantics {
                                    contentDescription =
                                        "Open recent chat ${chat.title}"
                                }
                                .clickable(role = Role.Button) {
                                    onOpenChat(chat)
                                }
                                .padding(vertical = 8.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Text(
                                text = chat.title,
                                color = BeeText,
                                fontSize = 15.sp,
                                maxLines = 1,
                                modifier = Modifier.weight(1f)
                            )
                            StatusChip(chat.status)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun MessageBubble(turn: ChatTurn) {
    val isUser = turn.role == "user"
    if (isUser) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.End
        ) {
            Box(
                modifier = Modifier
                    .widthIn(max = 640.dp)
                    .background(BeePanelAlt, RoundedCornerShape(24.dp))
                    .padding(horizontal = 18.dp, vertical = 12.dp)
            ) {
                MarkdownText(markdown = turn.content, color = BeeText)
            }
        }
    } else {
        Column(modifier = Modifier.fillMaxWidth().widthIn(max = 760.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                HexagonLogo(
                    modifier = Modifier.size(18.dp),
                    contentDescription = null
                )
                Spacer(Modifier.width(8.dp))
                Text(
                    text = "Planning bee",
                    color = BeeYellow,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Bold
                )
            }
            if (!turn.reasoning.isNullOrBlank()) {
                Spacer(Modifier.height(8.dp))
                ReasoningBlock(reasoning = turn.reasoning)
            }
            Spacer(Modifier.height(6.dp))
            MarkdownText(markdown = turn.content, color = BeeText)
        }
    }
}

@Composable
private fun StreamingBubble(
    content: String,
    reasoning: String,
    sinceMs: Long,
    waitingText: String?
) {
    var nowMs by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(sinceMs) {
        while (true) {
            nowMs = System.currentTimeMillis()
            delay(1000)
        }
    }
    // Never show the structured fences while they stream in.
    val visible = content.substringBefore("```beehive").trim()
    // Named states only, from real events: waiting for quota,
    // thinking (no visible text yet), then streaming.
    val stateLabel = when {
        waitingText != null -> waitingText
        visible.isBlank() ->
            "Thinking... " + formatElapsed(nowMs - sinceMs)
        else -> "Streaming... " + formatElapsed(nowMs - sinceMs)
    }
    Row(modifier = Modifier.fillMaxWidth()) {
        Column(
            modifier = Modifier
                .widthIn(max = 760.dp)
                .padding(horizontal = 2.dp, vertical = 6.dp)
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                CircularProgressIndicator(
                    color = BeeYellow,
                    modifier = Modifier.size(16.dp),
                    strokeWidth = 2.dp
                )
                Spacer(Modifier.width(10.dp))
                Text(
                    text = stateLabel,
                    color = BeeYellow,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier.semantics {
                        contentDescription = "Planning bee state: $stateLabel"
                    }
                )
            }
            if (reasoning.isNotBlank()) {
                Spacer(Modifier.height(8.dp))
                ReasoningBlock(reasoning = reasoning)
            }
            if (visible.isNotBlank()) {
                Spacer(Modifier.height(8.dp))
                MarkdownText(markdown = visible, color = BeeText)
            }
        }
    }
}

@Composable
private fun ReasoningBlock(reasoning: String) {
    var expanded by remember { mutableStateOf(false) }
    val capped = reasoning.take(3000)
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .background(BeePanel, RoundedCornerShape(16.dp))
            .padding(horizontal = 14.dp, vertical = 6.dp)
    ) {
        Text(
            text = if (expanded) "Thinking (hide)" else "Thinking (show)",
            color = BeeMuted,
            fontSize = 13.sp,
            fontWeight = FontWeight.Bold,
            modifier = Modifier
                .heightIn(min = 48.dp)
                .semantics {
                    contentDescription =
                        if (expanded) "Hide thinking" else "Show thinking"
                }
                .clickable(role = Role.Button) { expanded = !expanded }
                .padding(vertical = 12.dp)
        )
        if (expanded) {
            Spacer(Modifier.height(6.dp))
            SelectionContainer {
                Text(
                    text = capped + if (reasoning.length > capped.length) {
                        "\n\n[Thinking truncated.]"
                    } else {
                        ""
                    },
                    color = BeeMuted,
                    fontSize = 13.sp,
                    lineHeight = 18.sp
                )
            }
        }
    }
}

/**
 * Claude-style question card: one question, big tap targets, recommended
 * option marked as the bee's pick, free-text Other, Skip.
 */
@Composable
private fun QuestionCard(
    question: StructuredQuestion,
    index: Int,
    total: Int,
    otherText: String,
    previousAnswer: String? = null,
    onOtherChange: (String) -> Unit,
    onAnswer: (String) -> Unit,
    onBack: () -> Unit = {}
) {
    val haptics = LocalHapticFeedback.current
    fun answer(value: String) {
        haptics.performHapticFeedback(HapticFeedbackType.LongPress)
        onAnswer(value)
    }
    var visible by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { visible = true }
    AnimatedVisibility(
        visible = visible,
        enter = fadeIn(tween(260)) +
            slideInVertically(tween(260)) { it / 6 }
    ) {
    Panel(
        modifier = Modifier
            .fillMaxWidth()
            .semantics {
                contentDescription =
                    "Question ${index + 1} of $total: ${question.question}"
            }
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (index > 0) {
                Text(
                    text = "< Back",
                    color = BeeYellow,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier
                        .heightIn(min = 48.dp)
                        .semantics {
                            contentDescription = "Back to previous question"
                        }
                        .clickable(role = Role.Button) { onBack() }
                        .padding(horizontal = 12.dp, vertical = 12.dp)
                )
            }
            Text(
                text = "Question ${index + 1} of $total",
                color = BeeYellow,
                fontSize = 12.sp,
                fontWeight = FontWeight.Bold,
                modifier = Modifier.weight(1f)
            )
            Text(
                text = "Skip",
                color = BeeMuted,
                fontSize = 14.sp,
                fontWeight = FontWeight.Bold,
                modifier = Modifier
                    .heightIn(min = 48.dp)
                    .semantics {
                        contentDescription = "Skip this question"
                    }
                    .clickable(role = Role.Button) { answer(SKIP_ANSWER) }
                    .padding(horizontal = 12.dp, vertical = 12.dp)
            )
        }
        Spacer(Modifier.height(6.dp))
        Text(
            text = question.question,
            color = BeeText,
            fontSize = 19.sp,
            fontWeight = FontWeight.Bold,
            lineHeight = 25.sp
        )
        Spacer(Modifier.height(12.dp))
        question.options.forEachIndexed { i, option ->
            val isPick = i == question.recommended
            val isChosen = previousAnswer == option.label
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .heightIn(min = 48.dp)
                    .background(
                        if (isChosen || isPick) BeePickBg else BeePanelAlt,
                        RoundedCornerShape(18.dp)
                    )
                    .border(
                        if (isChosen) 2.dp else 0.dp,
                        if (isChosen) BeeYellow else Color.Transparent,
                        RoundedCornerShape(18.dp)
                    )
                    .semantics {
                        contentDescription = buildString {
                            append(option.label)
                            if (isPick) append(", bee's pick")
                            if (option.description.isNotBlank()) {
                                append(". ")
                                append(option.description)
                            }
                        }
                    }
                    .clickable(role = Role.RadioButton) {
                        answer(option.label)
                    }
                    .padding(horizontal = 16.dp, vertical = 14.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(
                            text = option.label,
                            color = BeeText,
                            fontSize = 16.sp,
                            fontWeight = FontWeight.Bold
                        )
                        if (isPick) {
                            Spacer(Modifier.width(10.dp))
                            Box(
                                modifier = Modifier
                                    .background(
                                        BeeYellow, RoundedCornerShape(999.dp)
                                    )
                                    .padding(horizontal = 8.dp, vertical = 3.dp)
                            ) {
                                Text(
                                    text = "Bee's pick",
                                    color = BeeOnYellow,
                                    fontSize = 11.sp,
                                    fontWeight = FontWeight.Bold
                                )
                            }
                        }
                    }
                    if (option.description.isNotBlank()) {
                        Spacer(Modifier.height(3.dp))
                        Text(
                            text = option.description,
                            color = BeeMuted,
                            fontSize = 13.sp,
                            lineHeight = 18.sp
                        )
                    }
                }
                Text(
                    text = "${i + 1}",
                    color = BeeMuted,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Bold
                )
            }
            Spacer(Modifier.height(8.dp))
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(
                value = otherText,
                onValueChange = onOtherChange,
                placeholder = {
                    Text("Other: type your own answer...", color = BeeMuted)
                },
                singleLine = true,
                modifier = Modifier.weight(1f),
                colors = beeTextFieldColors(),
                shape = RoundedCornerShape(16.dp)
            )
            Spacer(Modifier.width(8.dp))
            GhostButton(
                text = "Use other",
                enabled = otherText.isNotBlank()
            ) { answer(otherText.trim()) }
        }
    }
    }
}

// ------------------------------------------------------------ live plan

@Composable
private fun PlanPanel(state: ChatUiState, onEdited: () -> Unit) {
    val plan = state.plan
    Panel(
        modifier = Modifier
            .fillMaxWidth()
            .fillMaxHeight()
    ) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
        ) {
            Text(
                "Live plan",
                color = BeeText,
                fontSize = 19.sp,
                fontWeight = FontWeight.Bold
            )
            Spacer(Modifier.height(4.dp))
            Text(
                "Fills in as you chat. Edit anything; the draft is " +
                    "approval of this plan.",
                color = BeeMuted,
                fontSize = 13.sp,
                lineHeight = 18.sp
            )
            Spacer(Modifier.height(14.dp))
            if (plan == null || plan.isEmpty()) {
                Text(
                    "No plan yet. Describe an idea and answer the bee's " +
                        "questions; name, features, design and acceptance " +
                        "criteria will appear here.",
                    color = BeeMuted,
                    fontSize = 14.sp,
                    lineHeight = 20.sp
                )
            } else {
                PlanField("Name", plan.name) { value ->
                    state.plan = plan.copy(name = value); onEdited()
                }
                Row {
                    if (plan.genre.isNotBlank()) {
                        PlanBadge(plan.genre)
                        Spacer(Modifier.width(8.dp))
                    }
                    if (plan.scopeSize.isNotBlank()) {
                        PlanBadge("Scope ${plan.scopeSize}")
                        Spacer(Modifier.width(8.dp))
                    }
                    PlanBadge(
                        "${plan.coreFeatures.size} core features"
                    )
                }
                Spacer(Modifier.height(12.dp))
                Text(
                    "Type",
                    color = BeeMuted,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Bold
                )
                Spacer(Modifier.height(6.dp))
                Row {
                    ChoiceChip("Web", state.draftType == "web") {
                        state.draftType = "web"
                        state.plan = plan.copy(type = "web")
                    }
                    Spacer(Modifier.width(8.dp))
                    ChoiceChip(
                        "Android APK",
                        state.draftType == "android-apk"
                    ) {
                        state.draftType = "android-apk"
                        state.plan = plan.copy(type = "android-apk")
                    }
                }
                Spacer(Modifier.height(12.dp))
                Text(
                    "Destination",
                    color = BeeMuted,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Bold
                )
                Spacer(Modifier.height(6.dp))
                Row {
                    ChoiceChip("New repo", state.draftDestination == "new") {
                        state.draftDestination = "new"
                        state.plan = plan.copy(destinationKind = "new")
                    }
                    Spacer(Modifier.width(8.dp))
                    ChoiceChip(
                        "Existing repo",
                        state.draftDestination == "existing"
                    ) {
                        state.draftDestination = "existing"
                        state.plan = plan.copy(destinationKind = "existing")
                    }
                }
                Spacer(Modifier.height(10.dp))
                OutlinedTextField(
                    value = state.draftRepoName,
                    onValueChange = { value ->
                        state.draftRepoName = value
                        state.plan = plan.copy(destinationRepo = value)
                    },
                    label = { Text("Repo name", color = BeeMuted) },
                    placeholder = { Text("my-new-app", color = BeeMuted) },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                    colors = beeTextFieldColors(),
                shape = RoundedCornerShape(16.dp)
                )
                Spacer(Modifier.height(12.dp))
                PlanField("Summary", plan.summary, minLines = 2) { value ->
                    state.plan = plan.copy(summary = value); onEdited()
                }
                PlanListField(
                    "Core features (one per line)", plan.coreFeatures
                ) { value ->
                    state.plan = plan.copy(coreFeatures = value); onEdited()
                }
                PlanListField(
                    "Out of scope (one per line)", plan.outOfScope
                ) { value ->
                    state.plan = plan.copy(outOfScope = value); onEdited()
                }
                PlanListField("Later (one per line)", plan.later) { value ->
                    state.plan = plan.copy(later = value); onEdited()
                }
                PlanField("Design tokens", plan.design, minLines = 3) { value ->
                    state.plan = plan.copy(design = value); onEdited()
                }
                PlanListField(
                    "Acceptance criteria (one per line)",
                    plan.acceptanceCriteria
                ) { value ->
                    state.plan = plan.copy(acceptanceCriteria = value)
                    onEdited()
                }
                if (plan.assumptions.isNotEmpty()) {
                    PlanSectionTitle("Assumptions (tap x to drop)")
                    for (assumption in plan.assumptions) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Text(
                                "- $assumption",
                                color = BeeMuted,
                                fontSize = 13.sp,
                                lineHeight = 18.sp,
                                modifier = Modifier.weight(1f)
                            )
                            Text(
                                "x",
                                color = BeeRed,
                                fontSize = 15.sp,
                                fontWeight = FontWeight.Bold,
                                modifier = Modifier
                                    .clickable {
                                        state.plan = plan.copy(
                                            assumptions = plan.assumptions -
                                                assumption
                                        )
                                        onEdited()
                                    }
                                    .padding(horizontal = 8.dp, vertical = 4.dp)
                            )
                        }
                    }
                    Spacer(Modifier.height(10.dp))
                }
                if (plan.openQuestions.isNotEmpty()) {
                    PlanSectionTitle("Still open")
                    for (question in plan.openQuestions) {
                        Text(
                            "- $question",
                            color = BeeYellow,
                            fontSize = 13.sp,
                            lineHeight = 18.sp
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun PlanBadge(text: String) {
    Box(
        modifier = Modifier
            .background(BeePanelAlt, RoundedCornerShape(999.dp))
            .padding(horizontal = 10.dp, vertical = 5.dp)
    ) {
        Text(
            text,
            color = BeeYellow,
            fontSize = 11.sp,
            fontWeight = FontWeight.Bold
        )
    }
}

@Composable
private fun PlanSectionTitle(text: String) {
    Text(
        text,
        color = BeeMuted,
        fontSize = 13.sp,
        fontWeight = FontWeight.Bold
    )
    Spacer(Modifier.height(6.dp))
}

@Composable
private fun PlanField(
    label: String,
    value: String,
    minLines: Int = 1,
    onChange: (String) -> Unit
) {
    OutlinedTextField(
        value = value,
        onValueChange = onChange,
        label = { Text(label, color = BeeMuted) },
        minLines = minLines,
        modifier = Modifier.fillMaxWidth(),
        colors = beeTextFieldColors(),
                shape = RoundedCornerShape(16.dp)
    )
    Spacer(Modifier.height(12.dp))
}

@Composable
private fun PlanListField(
    label: String,
    values: List<String>,
    onChange: (List<String>) -> Unit
) {
    var text by remember(label) {
        mutableStateOf(values.joinToString("\n"))
    }
    // Refresh only on external (bee) changes, not on the user's typing:
    // while typing, the filtered lines already equal values.
    LaunchedEffect(values) {
        val typed = text.lines().map { it.trim() }
            .filter { it.isNotBlank() }
        if (typed != values) {
            text = values.joinToString("\n")
        }
    }
    OutlinedTextField(
        value = text,
        onValueChange = { newText ->
            text = newText
            onChange(
                newText.lines().map { it.trim() }.filter { it.isNotBlank() }
            )
        },
        label = { Text(label, color = BeeMuted) },
        minLines = 2,
        modifier = Modifier.fillMaxWidth(),
        colors = beeTextFieldColors(),
                shape = RoundedCornerShape(16.dp)
    )
    Spacer(Modifier.height(12.dp))
}

// ------------------------------------------------------------ result card

@Composable
private fun ResultCard(
    state: ChatUiState,
    onOpenUrl: (String) -> Boolean,
    onWorks: () -> Unit,
    onFixDraft: () -> Unit,
    onNextFeature: () -> Unit
) {
    val issue = state.sentIssue ?: return
    val status = state.resultStatus
    val done = state.chatStatus == "live" || state.chatStatus == "failed"
    Panel(modifier = Modifier.fillMaxWidth()) {
        Text(
            when (state.chatStatus) {
                "live" -> "Build published"
                "failed" -> "Build failed"
                else -> "Bees are building..."
            },
            color = when (state.chatStatus) {
                "live" -> BeeGreen
                "failed" -> BeeRed
                else -> BeeYellow
            },
            fontSize = 18.sp,
            fontWeight = FontWeight.Bold
        )
        Spacer(Modifier.height(6.dp))
        Text(
            "Issue #${issue.number}" +
                if (status?.title?.isNotBlank() == true) {
                    " - ${status.title}"
                } else {
                    ""
                },
            color = BeeMuted,
            fontSize = 14.sp
        )
        if (status != null) {
            if (status.result.isNotBlank()) {
                Spacer(Modifier.height(6.dp))
                Text(
                    "Result: ${status.result}",
                    color = BeeText,
                    fontSize = 14.sp
                )
            }
            if (status.judge.isNotBlank()) {
                Spacer(Modifier.height(6.dp))
                Text(
                    "Critic verdict: ${status.judge.take(600)}",
                    color = BeeMuted,
                    fontSize = 14.sp,
                    lineHeight = 19.sp
                )
            }
            for ((label, url) in status.links) {
                Spacer(Modifier.height(4.dp))
                Text(
                    "$label: $url",
                    color = BeeYellow,
                    fontSize = 13.sp,
                    modifier = Modifier.clickable { onOpenUrl(url) }
                )
            }
        } else {
            Spacer(Modifier.height(6.dp))
            Text(
                "Waiting for the factory status (checks every 15s). " +
                    "The Live page shows each bee.",
                color = BeeMuted,
                fontSize = 14.sp
            )
        }
        if (issue.htmlUrl.isNotBlank()) {
            Spacer(Modifier.height(4.dp))
            Text(
                issue.htmlUrl,
                color = BeeYellow,
                fontSize = 13.sp,
                modifier = Modifier.clickable { onOpenUrl(issue.htmlUrl) }
            )
        }
        if (done) {
            Spacer(Modifier.height(14.dp))
            Row {
                BeeButton(text = "Works") { onWorks() }
                Spacer(Modifier.width(8.dp))
                GhostButton(text = "Fix this") {
                    state.showFix = !state.showFix
                }
                Spacer(Modifier.width(8.dp))
                GhostButton(text = "Next feature") { onNextFeature() }
            }
            if (state.fixCount >= 2) {
                Spacer(Modifier.height(10.dp))
                Text(
                    "Two fixes already tried. Consider rolling back to " +
                        "the last good version in Projects instead of a " +
                        "third fix.",
                    color = BeeYellow,
                    fontSize = 13.sp,
                    lineHeight = 18.sp
                )
            }
            if (state.showFix) {
                Spacer(Modifier.height(12.dp))
                FixTemplate(state = state, onFixDraft = onFixDraft)
            }
        }
    }
}

@Composable
private fun FixTemplate(state: ChatUiState, onFixDraft: () -> Unit) {
    Column {
        Text(
            "Fix this (goes to the same repo, must-not-break list " +
                "included)",
            color = BeeText,
            fontSize = 15.sp,
            fontWeight = FontWeight.Bold
        )
        Spacer(Modifier.height(10.dp))
        OutlinedTextField(
            value = state.fixObserved,
            onValueChange = { state.fixObserved = it },
            label = { Text("What happened (observed)", color = BeeMuted) },
            minLines = 2,
            modifier = Modifier.fillMaxWidth(),
            colors = beeTextFieldColors(),
                shape = RoundedCornerShape(16.dp)
        )
        Spacer(Modifier.height(10.dp))
        OutlinedTextField(
            value = state.fixExpected,
            onValueChange = { state.fixExpected = it },
            label = { Text("What you expected", color = BeeMuted) },
            minLines = 2,
            modifier = Modifier.fillMaxWidth(),
            colors = beeTextFieldColors(),
                shape = RoundedCornerShape(16.dp)
        )
        Spacer(Modifier.height(10.dp))
        OutlinedTextField(
            value = state.fixScreenshotNote,
            onValueChange = { state.fixScreenshotNote = it },
            label = {
                Text(
                    "Screenshot note (what it looks like)",
                    color = BeeMuted
                )
            },
            minLines = 1,
            modifier = Modifier.fillMaxWidth(),
            colors = beeTextFieldColors(),
                shape = RoundedCornerShape(16.dp)
        )
        Spacer(Modifier.height(12.dp))
        BeeButton(
            text = "Draft fix issue",
            enabled = state.fixObserved.isNotBlank() &&
                state.fixExpected.isNotBlank()
        ) {
            val repo = state.draftRepoName.ifBlank {
                state.resultStatus?.destination
                    ?.substringAfter(":", "") ?: ""
            }
            val criteria = state.draftSpec?.acceptanceCriteria
                ?: state.plan?.acceptanceCriteria ?: emptyList()
            val fixSpec = DraftSpec(
                title = "Fix: ${state.fixObserved.take(60)}",
                type = state.draftType,
                destinationKind = "existing",
                destinationRepo = repo,
                genre = state.plan?.genre ?: "app",
                scopeSize = "S",
                summary = "Focused fix for $repo. Change only what " +
                    "this issue names.",
                requirements = listOf(
                    "Observed: ${state.fixObserved.trim()}",
                    "Expected: ${state.fixExpected.trim()}",
                    if (state.fixScreenshotNote.isNotBlank()) {
                        "Screenshot note: ${state.fixScreenshotNote.trim()}"
                    } else {
                        "No screenshot note provided."
                    },
                    "Change only the broken behavior; never redesign " +
                        "unrelated screens.",
                    "Never break the must-not-break acceptance criteria " +
                        "below."
                ),
                acceptanceCriteria = listOf(
                    "Given the reported steps, when the user repeats " +
                        "them, then the expected behavior happens."
                ) + criteria,
                outOfScope = listOf(
                    "New features", "Visual redesign",
                    "Refactoring unrelated code"
                ),
                assumptions = listOf(
                    "Existing repo root is upgraded in place."
                )
            )
            state.draftSpec = fixSpec
            state.draftDestination = "existing"
            state.draftRepoName = repo
            state.draftTitle = "[beehive] ${fixSpec.title}"
            state.draftBody = renderIssueBody(
                draft = fixSpec,
                type = state.draftType,
                destinationKind = "existing",
                destinationRepo = repo,
                constitution = ""
            )
            state.draftError = null
            state.draftWarnings = emptyList()
            state.critiqueNotes = emptyList()
            state.fixCount++
            state.showFix = false
            onFixDraft()
        }
    }
}

// ------------------------------------------------------------ draft panel

/** Hard cap for the whole write + critique + auto-fix chain. */
private const val DRAFT_CHAIN_CAP_MS = 240_000L

@Composable
private fun DraftPanel(
    store: SecureStore,
    local: LocalStore,
    state: ChatUiState,
    onOpenUrl: (String) -> Boolean,
    onSent: () -> Unit
) {
    val context = LocalContext.current

    fun transcript(): String =
        state.messages.joinToString("\n\n") { turn ->
            val who = if (turn.role == "user") "User" else "Planning bee"
            "$who: ${turn.content}"
        }

    fun applySpec(spec: DraftSpec) {
        state.draftSpec = spec
        val name = spec.title.removePrefix("[beehive]").trim()
            .ifBlank { state.plan?.name ?: state.draftRepoName.trim() }
        state.draftTitle = "[beehive] $name"
        state.draftBody = renderIssueBody(
            draft = spec,
            type = state.draftType,
            destinationKind = state.draftDestination,
            destinationRepo = state.draftRepoName.trim(),
            constitution = local.getConstitution()
        )
        state.sentIssue = null
    }

    fun validateNow(knownRepos: List<String>?) {
        val validation = validateDraft(
            title = state.draftTitle.trim(),
            body = state.draftBody.trim(),
            type = state.draftType,
            destinationKind = state.draftDestination,
            destinationRepo = state.draftRepoName.trim(),
            draft = state.draftSpec,
            knownRepos = knownRepos
        )
        state.draftWarnings = validation.warnings
        state.draftError = if (validation.errors.isEmpty()) {
            null
        } else {
            validation.errors.joinToString("\n")
        }
    }

    fun cancelDraft(message: String?) {
        state.draftGeneration++
        state.draftJob?.cancel()
        state.draftJob = null
        Api.cancelActiveChat()
        state.draftBusy = false
        state.critiqueBusy = false
        state.draftStage = null
        state.waitingText = null
        if (message != null) state.draftError = message
    }

    fun generateWithBee(fixNotes: String = "") {
        if (state.messages.isEmpty()) {
            state.draftError = "Chat first, then draft the issue."
            return
        }
        val repo = state.draftRepoName.trim()
        if (repo.isEmpty() || !repo.matches(REPO_NAME_REGEX)) {
            state.draftError =
                "Enter a valid destination repo name first (Live plan)."
            return
        }
        val apiKey = try {
            store.getNvidiaKey()
        } catch (e: Exception) {
            ""
        }
        if (apiKey.isBlank()) {
            state.draftError = "Add your NVIDIA API key in Settings first, " +
                "or use Format locally."
            return
        }
        // A fresh run supersedes any previous one; the generation
        // guard keeps a cancelled run from writing back into the UI.
        state.draftJob?.cancel()
        Api.cancelActiveChat()
        val generation = ++state.draftGeneration
        val deadlineMs = System.currentTimeMillis() + DRAFT_CHAIN_CAP_MS
        state.draftBusy = true
        state.critiqueBusy = false
        state.draftError = null
        state.critiqueNotes = emptyList()
        state.pendingFixNotes = emptyList()
        state.draftStage =
            if (fixNotes.isBlank()) "Writing draft" else "Auto-fixing"
        state.draftStartedMs = System.currentTimeMillis()
        state.waitingText = null

        fun remainingMs(): Long =
            deadlineMs - System.currentTimeMillis()

        fun current(): Boolean = generation == state.draftGeneration

        state.draftJob = state.appScope.launch {
            try {
                suspend fun draftCall(notes: String): DraftSpec {
                    val reply = Api.chat(
                        apiKey = apiKey,
                        messages = listOf(
                            ChatTurn(
                                "user",
                                draftPrompt(
                                    transcript = transcript(),
                                    plan = state.plan,
                                    constitution = local.getConstitution(),
                                    memory = state.memory.toList(),
                                    type = state.draftType,
                                    destinationKind = state.draftDestination,
                                    destinationRepo = repo,
                                    fixNotes = notes
                                )
                            )
                        ),
                        temperature = 0.3,
                        thinking = ThinkingMode.DRAFT,
                        responseSchema = draftSchema(),
                        maxTokens = 6144,
                        allowContinuation = true,
                        maxRetries = 1,
                        readTimeoutMs = 180_000,
                        onWaiting = { state.waitingText = it }
                    )
                    val json = extractJsonObject(reply.content)
                        ?: throw ApiException(
                            "The bee did not return a structured draft. " +
                                "Try again or use Format locally."
                        )
                    return DraftSpec.fromJson(json)
                }

                suspend fun critiqueCall(spec: DraftSpec): List<String> {
                    val reply = Api.chat(
                        apiKey = apiKey,
                        messages = listOf(
                            ChatTurn(
                                "user",
                                critiquePrompt(
                                    transcript(),
                                    memory = state.memory.toList(),
                                    planContext = (state.plan?.toJson()
                                        ?.toString() ?: "") +
                                        "\n" + local.getConstitution(),
                                    draftJson = org.json.JSONObject()
                                        .put("title", spec.title)
                                        .put("summary", spec.summary)
                                        .put(
                                            "requirements",
                                            org.json.JSONArray(
                                                spec.requirements
                                            )
                                        )
                                        .put(
                                            "acceptance_criteria",
                                            org.json.JSONArray(
                                                spec.acceptanceCriteria
                                            )
                                        )
                                        .put(
                                            "out_of_scope",
                                            org.json.JSONArray(
                                                spec.outOfScope
                                            )
                                        )
                                        .put(
                                            "assumptions",
                                            org.json.JSONArray(
                                                spec.assumptions
                                            )
                                        )
                                        .toString()
                                )
                            )
                        ),
                        temperature = 0.1,
                        thinking = ThinkingMode.CRITIQUE,
                        responseSchema = critiqueSchema(),
                        maxTokens = 4096,
                        maxRetries = 1,
                        readTimeoutMs = 120_000,
                        onWaiting = { state.waitingText = it }
                    )
                    // Empty/unparseable critique is a failed check,
                    // never a silent "clean pass".
                    val json = extractJsonObject(reply.content)
                        ?: throw ApiException(
                            "critic returned no structured notes"
                        )
                    return json.stringList("problems").map { "Problem: $it" } +
                        json.stringList("invented").map { "Invented: $it" } +
                        json.stringList("missing").map { "Missing: $it" }
                }

                // Phase 1: write. The draft is shown the moment it
                // exists; nothing after this point can hide it.
                var spec = withTimeout(remainingMs().coerceAtLeast(1L)) {
                    draftCall(fixNotes)
                }
                if (!current()) return@launch
                applySpec(spec)
                validateNow(null)
                state.draftBusy = false

                // Phase 2: critique, non-blocking. The draft above is
                // already readable and sendable while this runs.
                state.critiqueBusy = true
                state.draftStage = "Critic checking"
                val notes = try {
                    withTimeout(remainingMs().coerceAtLeast(1L)) {
                        critiqueCall(spec)
                    }
                } catch (e: TimeoutCancellationException) {
                    Api.cancelActiveChat()
                    if (current()) {
                        state.critiqueNotes = listOf(
                            "Critic check timed out; the draft above " +
                                "is unchecked. Send it, or generate again."
                        )
                    }
                    return@launch
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    if (current()) {
                        state.critiqueNotes = listOf(
                            "Critic check failed (${e.message}); the " +
                                "draft above is unchecked."
                        )
                    }
                    return@launch
                }
                if (!current()) return@launch
                state.critiqueBusy = false

                // Repo-name validation refresh, best effort.
                val token = try {
                    store.getGithubToken()
                } catch (e: Exception) {
                    ""
                }
                val knownRepos = Api.listOrgRepos(token)
                    ?: Api.fetchProjects()?.map { project ->
                        project.repo.substringAfterLast("/")
                    }
                if (!current()) return@launch
                validateNow(knownRepos)

                if (notes.isEmpty()) {
                    state.critiqueNotes =
                        listOf("Critic pass clean: nothing invented or missing.")
                    return@launch
                }
                // Severe = contradiction / unbuildable / invented.
                // Those auto-fix once; softer gaps wait for the user.
                val severe = notes.any {
                    it.startsWith("Problem:") || it.startsWith("Invented:")
                }
                if (!severe || fixNotes.isNotBlank()) {
                    state.critiqueNotes = notes
                    state.pendingFixNotes = notes
                    return@launch
                }
                state.critiqueNotes =
                    listOf("Critic found severe issues; auto-fixing once:") +
                        notes
                state.draftBusy = true
                state.draftStage = "Auto-fixing"
                spec = withTimeout(remainingMs().coerceAtLeast(1L)) {
                    draftCall(notes.joinToString("\n"))
                }
                if (!current()) return@launch
                applySpec(spec)
                validateNow(knownRepos)
                state.pendingFixNotes = emptyList()
            } catch (e: TimeoutCancellationException) {
                Api.cancelActiveChat()
                if (current()) {
                    state.draftError =
                        "Drafting hit the 4-minute cap and stopped. " +
                            "Try again, or use Format locally to build " +
                            "the issue from the live plan instantly."
                }
            } catch (e: CancellationException) {
                // User pressed Cancel / Format locally: that path
                // already put a visible message on screen.
                if (current()) {
                    state.draftError =
                        "Draft cancelled. Your plan is untouched; " +
                            "generate again or use Format locally."
                }
            } catch (e: Exception) {
                if (current()) {
                    state.draftError =
                        (e.message ?: "Draft generation failed.") +
                            " You can also use Format locally."
                }
            } finally {
                if (current()) {
                    state.draftBusy = false
                    state.critiqueBusy = false
                    state.draftStage = null
                    state.waitingText = null
                    state.draftJob = null
                }
            }
        }
    }

    fun formatLocally() {
        val plan = state.plan
        if (plan == null || plan.isEmpty()) {
            state.draftError =
                "No live plan yet. Chat first, or generate with the bee."
            return
        }
        val repo = state.draftRepoName.trim()
        if (repo.isEmpty() || !repo.matches(REPO_NAME_REGEX)) {
            state.draftError = "Enter a valid destination repo name first."
            return
        }
        // Escape hatch: stop any bee draft so it cannot overwrite
        // the local draft a minute later.
        val wasBusy = state.draftBusy || state.critiqueBusy
        cancelDraft(null)
        state.draftError = null
        state.pendingFixNotes = emptyList()
        state.critiqueNotes = if (wasBusy) {
            listOf("Bee draft cancelled; formatted locally from the plan.")
        } else {
            emptyList()
        }
        applySpec(
            DraftSpec(
                title = plan.name.ifBlank { repo },
                type = state.draftType,
                destinationKind = state.draftDestination,
                destinationRepo = repo,
                genre = plan.genre,
                scopeSize = plan.scopeSize.ifBlank { "M" },
                summary = plan.summary,
                requirements = plan.coreFeatures,
                acceptanceCriteria = plan.acceptanceCriteria,
                outOfScope = plan.outOfScope,
                later = plan.later,
                assumptions = plan.assumptions,
                openQuestions = plan.openQuestions,
                designTokens = plan.design
            )
        )
        validateNow(null)
    }

    fun sendIssue() {
        // App-level scope: tab/page switches must not kill the send.
        state.appScope.launch {
            val token = try {
                store.getGithubToken()
            } catch (e: Exception) {
                ""
            }
            val knownRepos = Api.listOrgRepos(token)
                ?: try {
                    Api.fetchProjects()?.map { it.repo.substringAfterLast("/") }
                } catch (e: Exception) {
                    null
                }
            val validation = validateDraft(
                title = state.draftTitle.trim(),
                body = state.draftBody.trim(),
                type = state.draftType,
                destinationKind = state.draftDestination,
                destinationRepo = state.draftRepoName.trim(),
                draft = state.draftSpec,
                knownRepos = knownRepos
            )
            state.draftWarnings = validation.warnings
            if (!validation.ok) {
                state.draftError = validation.errors.joinToString("\n")
                return@launch
            }
            if (token.isBlank()) {
                state.draftError = "Add your GitHub token in Settings first."
                return@launch
            }
            state.sendingIssue = true
            state.draftError = null
            try {
                state.sentIssue = Api.createIssue(
                    token,
                    state.draftTitle.trim(),
                    state.draftBody.trim()
                )
                state.chatStatus = "building"
                state.resultStatus = null
                // Notify when this build finishes, even if the app
                // goes to the background (see Notify.kt for limits).
                BuildNotifications.watch(
                    context,
                    0L,
                    state.draftTitle.trim()
                )
                onSent()
            } catch (e: CancellationException) {
                state.draftError =
                    "Sending was cancelled before it finished. " +
                        "Check GitHub before sending again."
            } catch (e: Exception) {
                state.draftError = e.message ?: "Sending the issue failed."
            } finally {
                state.sendingIssue = false
            }
        }
    }

    val scrollState = rememberScrollState()
    // Errors render near the top of the panel; if the user had
    // scrolled down to the body, bring the error back into view.
    LaunchedEffect(state.draftError) {
        if (state.draftError != null) scrollState.animateScrollTo(0)
    }
    // Elapsed clock for the stage status line.
    var nowMs by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(state.draftBusy, state.critiqueBusy) {
        while (state.draftBusy || state.critiqueBusy) {
            nowMs = System.currentTimeMillis()
            delay(500L)
        }
    }

    Panel(
        modifier = Modifier
            .fillMaxWidth()
            .fillMaxHeight()
    ) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(scrollState)
        ) {
            Text(
                text = "Issue draft",
                color = BeeText,
                fontSize = 20.sp,
                fontWeight = FontWeight.Bold
            )
            Spacer(Modifier.height(4.dp))
            Text(
                text = "Structured spec with acceptance criteria, " +
                    "critic-checked. Sent only when you press Send issue.",
                color = BeeMuted,
                fontSize = 13.sp,
                lineHeight = 18.sp
            )
            Spacer(Modifier.height(14.dp))

            Text(
                "Type (your choice wins)",
                color = BeeMuted,
                fontSize = 13.sp,
                fontWeight = FontWeight.Bold
            )
            Spacer(Modifier.height(6.dp))
            Row {
                ChoiceChip("Web", state.draftType == "web") {
                    state.draftType = "web"
                }
                Spacer(Modifier.width(8.dp))
                ChoiceChip(
                    "Android APK",
                    state.draftType == "android-apk"
                ) { state.draftType = "android-apk" }
            }
            Spacer(Modifier.height(12.dp))
            Text(
                "Destination",
                color = BeeMuted,
                fontSize = 13.sp,
                fontWeight = FontWeight.Bold
            )
            Spacer(Modifier.height(6.dp))
            Row {
                ChoiceChip("New repo", state.draftDestination == "new") {
                    state.draftDestination = "new"
                }
                Spacer(Modifier.width(8.dp))
                ChoiceChip(
                    "Existing repo",
                    state.draftDestination == "existing"
                ) { state.draftDestination = "existing" }
            }
            Spacer(Modifier.height(10.dp))
            OutlinedTextField(
                value = state.draftRepoName,
                onValueChange = { state.draftRepoName = it },
                label = { Text("Repo name", color = BeeMuted) },
                placeholder = { Text("my-new-app", color = BeeMuted) },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
                colors = beeTextFieldColors(),
                shape = RoundedCornerShape(16.dp)
            )
            Spacer(Modifier.height(14.dp))

            Row {
                BeeButton(
                    text = when {
                        state.draftBusy -> "Drafting..."
                        state.critiqueBusy -> "Checking..."
                        else -> "Generate with bee"
                    },
                    enabled = !state.draftBusy && !state.critiqueBusy
                ) { generateWithBee() }
                Spacer(Modifier.width(8.dp))
                // Always enabled: the instant escape hatch, even
                // while the bee is mid-draft.
                GhostButton(text = "Format locally") { formatLocally() }
                if (state.draftBusy || state.critiqueBusy) {
                    Spacer(Modifier.width(8.dp))
                    GhostButton(text = "Cancel", textColor = BeeRed) {
                        cancelDraft(
                            "Draft cancelled. Your plan is untouched; " +
                                "generate again or use Format locally."
                        )
                    }
                }
            }

            // Live stage status with elapsed clock, directly under
            // the buttons so progress is never a silent wait.
            if (state.draftBusy || state.critiqueBusy) {
                val elapsedSec = ((nowMs - state.draftStartedMs) / 1000L)
                    .coerceAtLeast(0L)
                val clock = "%d:%02d".format(
                    Locale.US, elapsedSec / 60, elapsedSec % 60
                )
                Spacer(Modifier.height(12.dp))
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier
                        .fillMaxWidth()
                        .background(BeePanelAlt, RoundedCornerShape(18.dp))
                        .padding(horizontal = 14.dp, vertical = 12.dp)
                ) {
                    CircularProgressIndicator(
                        color = BeeYellow,
                        modifier = Modifier.size(18.dp),
                        strokeWidth = 2.dp
                    )
                    Spacer(Modifier.width(12.dp))
                    Column {
                        Text(
                            text = "${state.draftStage ?: "Working"}... " +
                                clock,
                            color = BeeText,
                            fontSize = 15.sp,
                            fontWeight = FontWeight.Bold
                        )
                        Text(
                            text = state.waitingText ?: if (
                                state.critiqueBusy
                            ) {
                                "Draft is ready below; critic notes " +
                                    "land here when done."
                            } else {
                                "Usually under a minute. Cancel or " +
                                    "Format locally any time."
                            },
                            color = BeeMuted,
                            fontSize = 13.sp,
                            lineHeight = 18.sp
                        )
                    }
                }
            }

            // Error first, above Title: a failure must never hide
            // below the fold again.
            state.draftError?.let { message ->
                Spacer(Modifier.height(12.dp))
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .background(BeePanelAlt, RoundedCornerShape(18.dp))
                        .border(1.dp, BeeRed, RoundedCornerShape(18.dp))
                        .padding(horizontal = 14.dp, vertical = 12.dp)
                ) {
                    ErrorText(message)
                }
            }

            if (state.critiqueNotes.isNotEmpty()) {
                Spacer(Modifier.height(12.dp))
                Panel(modifier = Modifier.fillMaxWidth()) {
                    Text(
                        "Critic check",
                        color = BeeYellow,
                        fontSize = 14.sp,
                        fontWeight = FontWeight.Bold
                    )
                    for (note in state.critiqueNotes) {
                        Spacer(Modifier.height(4.dp))
                        Text(
                            "- $note",
                            color = BeeMuted,
                            fontSize = 13.sp,
                            lineHeight = 18.sp
                        )
                    }
                    if (state.pendingFixNotes.isNotEmpty() &&
                        !state.draftBusy && !state.critiqueBusy
                    ) {
                        Spacer(Modifier.height(10.dp))
                        GhostButton(text = "Fix with bee") {
                            generateWithBee(
                                state.pendingFixNotes.joinToString("\n")
                            )
                        }
                    }
                }
            }
            if (state.draftWarnings.isNotEmpty()) {
                Spacer(Modifier.height(12.dp))
                for (warning in state.draftWarnings) {
                    Text(
                        "Warning: $warning",
                        color = BeeYellow,
                        fontSize = 13.sp,
                        lineHeight = 18.sp
                    )
                    Spacer(Modifier.height(4.dp))
                }
            }

            Spacer(Modifier.height(14.dp))
            OutlinedTextField(
                value = state.draftTitle,
                onValueChange = { state.draftTitle = it },
                label = { Text("Title", color = BeeMuted) },
                placeholder = { Text("[beehive] my-new-app", color = BeeMuted) },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
                colors = beeTextFieldColors(),
                shape = RoundedCornerShape(16.dp)
            )
            Spacer(Modifier.height(12.dp))
            OutlinedTextField(
                value = state.draftBody,
                onValueChange = { state.draftBody = it },
                label = {
                    Text(
                        "Body (Type, Destination, full spec)",
                        color = BeeMuted
                    )
                },
                minLines = 12,
                modifier = Modifier.fillMaxWidth(),
                colors = beeTextFieldColors(),
                shape = RoundedCornerShape(16.dp)
            )

            state.sentIssue?.let { issue ->
                Spacer(Modifier.height(12.dp))
                Text(
                    text = "Issue #${issue.number} sent. The bees can " +
                        "start. Result card is in the chat.",
                    color = BeeGreen,
                    fontSize = 15.sp,
                    fontWeight = FontWeight.Bold
                )
                if (issue.htmlUrl.isNotBlank()) {
                    Spacer(Modifier.height(4.dp))
                    Text(
                        text = issue.htmlUrl,
                        color = BeeYellow,
                        fontSize = 13.sp,
                        modifier = Modifier.clickable {
                            onOpenUrl(issue.htmlUrl)
                        }
                    )
                }
            }

            Spacer(Modifier.height(16.dp))
            BeeButton(
                text = if (state.sendingIssue) "Sending..." else "Send issue",
                enabled = !state.sendingIssue && !state.draftBusy
            ) { sendIssue() }
        }
    }
}

@Composable
fun beeTextFieldColors() = OutlinedTextFieldDefaults.colors(
    focusedBorderColor = BeeYellow,
    unfocusedBorderColor = BeeBorder,
    focusedTextColor = BeeText,
    unfocusedTextColor = BeeText,
    cursorColor = BeeYellow,
    // Panel-colored container so the floating label notch blends
    // into the panel instead of showing a black rectangle.
    focusedContainerColor = BeePanel,
    unfocusedContainerColor = BeePanel
)
