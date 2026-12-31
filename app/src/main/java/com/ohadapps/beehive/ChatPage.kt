package com.ohadapps.beehive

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
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

private const val PLANNING_SYSTEM_PROMPT =
    "You are the planning bee in beehive, a small software factory. " +
        "The user plans an app with you before worker bees (designer, engineer, " +
        "programmer, critic) build it from a GitHub issue. " +
        "Help turn the idea into a precise, buildable spec: purpose, screens, " +
        "exact behavior, data, edge cases, and what done looks like. " +
        "Ask short clarifying questions when a decision matters; otherwise propose " +
        "a concrete default and keep moving. Prefer small, real, visible apps. " +
        "Default to a web app; an Android APK only if the user explicitly chooses it. " +
        "You do not build anything yourself and you never claim something was built. " +
        "Write in English only. Be concrete and brief; use short lists when they help."

class ChatUiState {
    val messages = mutableStateListOf<ChatTurn>()
    var input by mutableStateOf("")
    var busy by mutableStateOf(false)
    var busySinceMs by mutableLongStateOf(0L)
    var error by mutableStateOf<String?>(null)

    var showDraft by mutableStateOf(false)
    var draftType by mutableStateOf("web") // "web" or "android-apk"
    var draftDestination by mutableStateOf("new") // "new" or "existing"
    var draftRepoName by mutableStateOf("")
    var draftTitle by mutableStateOf("")
    var draftBody by mutableStateOf("")
    var draftBusy by mutableStateOf(false)
    var draftError by mutableStateOf<String?>(null)
    var sentIssue by mutableStateOf<CreatedIssue?>(null)
    var sendingIssue by mutableStateOf(false)

    // Guards against a cancelled request writing back into the UI.
    var requestGeneration = 0
    var currentJob: Job? = null
}

@Composable
fun ChatPage(store: SecureStore, state: ChatUiState) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    val listState = rememberLazyListState()

    LaunchedEffect(state.messages.size, state.busy) {
        val count = state.messages.size + if (state.busy) 1 else 0
        if (count > 0) listState.animateScrollToItem(count - 1)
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
        val generation = ++state.requestGeneration
        val history = listOf(ChatTurn("system", PLANNING_SYSTEM_PROMPT)) +
            state.messages.takeLast(40)
        state.currentJob = scope.launch {
            try {
                val reply = Api.chat(apiKey, history)
                if (generation == state.requestGeneration) {
                    state.messages.add(
                        ChatTurn("assistant", reply.content, reply.reasoning)
                    )
                }
            } catch (e: CancellationException) {
                // User cancelled; nothing to show.
            } catch (e: Exception) {
                if (generation == state.requestGeneration) {
                    state.error = e.message ?: "Chat request failed."
                }
            } finally {
                if (generation == state.requestGeneration) state.busy = false
            }
        }
    }

    fun sendInput() {
        val text = state.input.trim()
        if (text.isEmpty() || state.busy) return
        state.messages.add(ChatTurn("user", text))
        state.input = ""
        requestReply()
    }

    fun cancelRequest() {
        state.requestGeneration++
        state.currentJob?.cancel()
        state.currentJob = null
        state.busy = false
    }

    fun newChat() {
        cancelRequest()
        state.messages.clear()
        state.input = ""
        state.error = null
        state.showDraft = false
        state.draftTitle = ""
        state.draftBody = ""
        state.draftError = null
        state.sentIssue = null
    }

    Row(modifier = Modifier.fillMaxSize()) {
        Column(
            modifier = Modifier
                .weight(1f)
                .fillMaxHeight()
                .imePadding()
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(modifier = Modifier.weight(1f)) {
                    PageTitle(
                        title = "Chat",
                        subtitle = "Planning mode with the planning bee (Nemotron 3 Ultra, high thinking)."
                    )
                }
                GhostButton(text = "New chat", onClick = { newChat() })
                Spacer(Modifier.width(10.dp))
                BeeButton(
                    text = if (state.showDraft) "Hide draft" else "Draft issue",
                    enabled = state.messages.isNotEmpty()
                ) {
                    state.showDraft = !state.showDraft
                }
            }
            Spacer(Modifier.height(14.dp))

            Box(modifier = Modifier.weight(1f).fillMaxWidth()) {
                if (state.messages.isEmpty() && !state.busy) {
                    EmptyChat(onPick = { state.input = it })
                } else {
                    LazyColumn(
                        state = listState,
                        modifier = Modifier.fillMaxSize(),
                        verticalArrangement = Arrangement.spacedBy(12.dp)
                    ) {
                        items(state.messages) { turn -> MessageBubble(turn) }
                        if (state.busy) {
                            item { ThinkingRow(sinceMs = state.busySinceMs) }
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

            Spacer(Modifier.height(12.dp))
            Row(verticalAlignment = Alignment.Bottom) {
                OutlinedTextField(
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
                    colors = beeTextFieldColors()
                )
                Spacer(Modifier.width(10.dp))
                if (state.busy) {
                    GhostButton(text = "Cancel", textColor = BeeRed) {
                        cancelRequest()
                    }
                } else {
                    BeeButton(
                        text = "Send",
                        enabled = state.input.isNotBlank()
                    ) { sendInput() }
                }
            }
        }

        if (state.showDraft) {
            Spacer(Modifier.width(16.dp))
            DraftPanel(
                store = store,
                state = state,
                onOpenUrl = { url -> openUrl(context, url) }
            )
        }
    }
}

@Composable
private fun EmptyChat(onPick: (String) -> Unit) {
    Column(
        modifier = Modifier.fillMaxSize().padding(24.dp),
        verticalArrangement = Arrangement.Center
    ) {
        HexagonLogo(modifier = Modifier.size(56.dp))
        Spacer(Modifier.height(16.dp))
        Text(
            text = "Plan the next build with the planning bee.",
            color = BeeText,
            fontSize = 22.sp,
            fontWeight = FontWeight.Bold
        )
        Spacer(Modifier.height(8.dp))
        Text(
            text = "Chat until the spec is sharp, then press Draft issue. " +
                "Nothing is sent to GitHub until you approve the draft.",
            color = BeeMuted,
            fontSize = 15.sp,
            lineHeight = 21.sp
        )
        Spacer(Modifier.height(20.dp))
        val examples = listOf(
            "I want a small web app that...",
            "Plan a game where...",
            "I want an Android APK for this tablet that..."
        )
        for (example in examples) {
            Box(
                modifier = Modifier
                    .background(BeePanel, RoundedCornerShape(8.dp))
                    .border(1.dp, BeeBorder, RoundedCornerShape(8.dp))
                    .clickable { onPick(example) }
                    .padding(horizontal = 14.dp, vertical = 10.dp)
            ) {
                Text(text = example, color = BeeText, fontSize = 14.sp)
            }
            Spacer(Modifier.height(8.dp))
        }
    }
}

@Composable
private fun MessageBubble(turn: ChatTurn) {
    val isUser = turn.role == "user"
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = if (isUser) Arrangement.End else Arrangement.Start
    ) {
        Column(
            modifier = Modifier
                .widthIn(max = 720.dp)
                .background(
                    if (isUser) BeeYellow else BeePanelAlt,
                    RoundedCornerShape(12.dp)
                )
                .padding(horizontal = 16.dp, vertical = 12.dp)
        ) {
            Text(
                text = if (isUser) "You" else "Planning bee",
                color = if (isUser) Color(0xFF5A4500) else BeeYellow,
                fontSize = 12.sp,
                fontWeight = FontWeight.Bold
            )
            if (!turn.reasoning.isNullOrBlank()) {
                Spacer(Modifier.height(6.dp))
                ReasoningBlock(reasoning = turn.reasoning)
            }
            Spacer(Modifier.height(4.dp))
            SelectionContainer {
                Text(
                    text = turn.content,
                    color = if (isUser) Color.Black else BeeText,
                    fontSize = 16.sp,
                    lineHeight = 23.sp
                )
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
            .background(BeePanel, RoundedCornerShape(8.dp))
            .border(1.dp, BeeBorder, RoundedCornerShape(8.dp))
            .padding(horizontal = 12.dp, vertical = 8.dp)
    ) {
        Text(
            text = if (expanded) "Thinking summary (hide)" else "Thinking summary (show)",
            color = BeeMuted,
            fontSize = 13.sp,
            fontWeight = FontWeight.Bold,
            modifier = Modifier.clickable { expanded = !expanded }
        )
        if (expanded) {
            Spacer(Modifier.height(6.dp))
            SelectionContainer {
                Text(
                    text = capped + if (reasoning.length > capped.length) {
                        "\n\n[Thinking summary truncated.]"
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

@Composable
private fun ThinkingRow(sinceMs: Long) {
    var nowMs by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(sinceMs) {
        while (true) {
            nowMs = System.currentTimeMillis()
            delay(1000)
        }
    }
    Row(verticalAlignment = Alignment.CenterVertically) {
        CircularProgressIndicator(
            color = BeeYellow,
            modifier = Modifier.size(20.dp),
            strokeWidth = 2.dp
        )
        Spacer(Modifier.width(12.dp))
        Text(
            text = "The planning bee is thinking... " +
                formatElapsed(nowMs - sinceMs),
            color = BeeMuted,
            fontSize = 15.sp
        )
    }
}

// ------------------------------------------------------------ draft panel

@Composable
private fun DraftPanel(
    store: SecureStore,
    state: ChatUiState,
    onOpenUrl: (String) -> Boolean
) {
    val scope = rememberCoroutineScope()

    fun validateChoices(): String? {
        if (state.messages.isEmpty()) return "Chat first, then draft the issue."
        val repo = state.draftRepoName.trim()
        if (repo.isEmpty()) return "Enter the destination repo name."
        if (!repo.matches(Regex("[A-Za-z0-9_.-]+"))) {
            return "Repo name may only contain letters, digits, dot, dash and underscore."
        }
        return null
    }

    fun applyDraft(rawTitle: String, rawSpec: String) {
        val name = rawTitle
            .removePrefix("[beehive]")
            .trim()
            .ifBlank { state.draftRepoName.trim() }
        state.draftTitle = "[beehive] $name"
        val specLines = rawSpec.lines().toMutableList()
        // Drop any Type:/Destination: lines the model wrote; ours are exact.
        var i = 0
        while (i < specLines.size && i < 6) {
            val line = specLines[i].trim()
            if (line.startsWith("Type:") || line.startsWith("Destination:")) {
                specLines.removeAt(i)
            } else {
                i++
            }
        }
        val spec = specLines.joinToString("\n").trim()
        state.draftBody = "Type: ${state.draftType}\n" +
            "Destination: ${state.draftDestination}:${state.draftRepoName.trim()}\n\n" +
            spec
        state.sentIssue = null
    }

    fun generateWithBee() {
        val problem = validateChoices()
        if (problem != null) {
            state.draftError = problem
            return
        }
        val apiKey = try {
            store.getNvidiaKey()
        } catch (e: Exception) {
            state.draftError = "Could not read the saved NVIDIA key: ${e.message}"
            return
        }
        if (apiKey.isBlank()) {
            state.draftError = "Add your NVIDIA API key in Settings first, " +
                "or use Format locally."
            return
        }
        state.draftBusy = true
        state.draftError = null
        val transcript = transcriptOf(state.messages).takeLast(60_000)
        val prompt = "Turn the planning conversation below into a GitHub issue " +
            "for the beehive worker bees.\n\n" +
            "Output exactly this format and nothing else:\n" +
            "First line: [beehive] <short app name>\n" +
            "Second line: Type: ${state.draftType}\n" +
            "Third line: Destination: ${state.draftDestination}:" +
            "${state.draftRepoName.trim()}\n" +
            "Then a blank line, then the full spec in English: purpose, screens, " +
            "exact behavior, data, edge cases, design notes, and acceptance " +
            "checks. Be precise and complete; the bees build only from this issue. " +
            "Do not invent features that contradict the conversation.\n\n" +
            "Conversation:\n$transcript"
        scope.launch {
            try {
                val reply = Api.chat(
                    apiKey = apiKey,
                    messages = listOf(ChatTurn("user", prompt)),
                    temperature = 0.3
                )
                val cleaned = reply.content
                    .removePrefix("```")
                    .removeSuffix("```")
                    .trim()
                val lines = cleaned.lines()
                val titleIndex = lines.indexOfFirst {
                    it.trim().startsWith("[beehive]")
                }
                if (titleIndex < 0) {
                    state.draftError =
                        "The bee did not return a [beehive] title. Try again " +
                            "or use Format locally."
                } else {
                    val title = lines[titleIndex].trim()
                    val spec = lines.drop(titleIndex + 1).joinToString("\n")
                    applyDraft(title, spec)
                }
            } catch (e: CancellationException) {
                // ignore
            } catch (e: Exception) {
                state.draftError = e.message ?: "Draft generation failed."
            } finally {
                state.draftBusy = false
            }
        }
    }

    fun formatLocally() {
        val problem = validateChoices()
        if (problem != null) {
            state.draftError = problem
            return
        }
        state.draftError = null
        val spec = "## Spec\n\nBuild the app planned in the conversation below. " +
            "Follow it exactly; where it is silent, choose the simplest option " +
            "that works.\n\n## Planning conversation\n\n" +
            transcriptOf(state.messages)
        applyDraft(state.draftRepoName.trim(), spec)
    }

    fun sendIssue() {
        val title = state.draftTitle.trim()
        val body = state.draftBody.trim()
        val expectedType = "Type: ${state.draftType}"
        val expectedDestination = "Destination: ${state.draftDestination}:" +
            state.draftRepoName.trim()
        state.draftError = when {
            title.isEmpty() || body.isEmpty() ->
                "Generate or write the draft first."
            !title.startsWith("[beehive]") ->
                "The title must start with [beehive]."
            !body.lines().any { it.trim() == expectedType } ->
                "The body must contain the exact line \"$expectedType\". " +
                    "Fix it or regenerate the draft."
            !body.lines().any { it.trim() == expectedDestination } ->
                "The body must contain the exact line \"$expectedDestination\". " +
                    "Fix it or regenerate the draft."
            else -> null
        }
        if (state.draftError != null) return

        val token = try {
            store.getGithubToken()
        } catch (e: Exception) {
            state.draftError = "Could not read the saved GitHub token: ${e.message}"
            return
        }
        if (token.isBlank()) {
            state.draftError = "Add your GitHub token in Settings first."
            return
        }
        state.sendingIssue = true
        state.sentIssue = null
        scope.launch {
            try {
                state.sentIssue = Api.createIssue(token, title, body)
            } catch (e: CancellationException) {
                // ignore
            } catch (e: Exception) {
                state.draftError = e.message ?: "Sending the issue failed."
            } finally {
                state.sendingIssue = false
            }
        }
    }

    Panel(
        modifier = Modifier
            .width(440.dp)
            .fillMaxHeight()
    ) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
        ) {
            Text(
                text = "Issue draft",
                color = BeeText,
                fontSize = 20.sp,
                fontWeight = FontWeight.Bold
            )
            Spacer(Modifier.height(4.dp))
            Text(
                text = "Review and edit everything. The issue is sent only " +
                    "when you press Send issue.",
                color = BeeMuted,
                fontSize = 13.sp,
                lineHeight = 18.sp
            )
            Spacer(Modifier.height(16.dp))

            Text(text = "Type", color = BeeMuted, fontSize = 13.sp,
                fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(6.dp))
            Row {
                ChoiceChip(
                    label = "Web",
                    selected = state.draftType == "web"
                ) { state.draftType = "web" }
                Spacer(Modifier.width(8.dp))
                ChoiceChip(
                    label = "Android APK",
                    selected = state.draftType == "android-apk"
                ) { state.draftType = "android-apk" }
            }
            Spacer(Modifier.height(14.dp))

            Text(text = "Destination", color = BeeMuted, fontSize = 13.sp,
                fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(6.dp))
            Row {
                ChoiceChip(
                    label = "New repo",
                    selected = state.draftDestination == "new"
                ) { state.draftDestination = "new" }
                Spacer(Modifier.width(8.dp))
                ChoiceChip(
                    label = "Existing repo",
                    selected = state.draftDestination == "existing"
                ) { state.draftDestination = "existing" }
            }
            Spacer(Modifier.height(12.dp))
            OutlinedTextField(
                value = state.draftRepoName,
                onValueChange = { state.draftRepoName = it },
                label = { Text("Repo name", color = BeeMuted) },
                placeholder = { Text("my-new-app", color = BeeMuted) },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
                colors = beeTextFieldColors()
            )
            Spacer(Modifier.height(14.dp))

            Row {
                BeeButton(
                    text = if (state.draftBusy) "Drafting..." else "Generate with bee",
                    enabled = !state.draftBusy
                ) { generateWithBee() }
                Spacer(Modifier.width(8.dp))
                GhostButton(
                    text = "Format locally",
                    enabled = !state.draftBusy
                ) { formatLocally() }
            }
            if (state.draftBusy) {
                Spacer(Modifier.height(10.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    CircularProgressIndicator(
                        color = BeeYellow,
                        modifier = Modifier.size(18.dp),
                        strokeWidth = 2.dp
                    )
                    Spacer(Modifier.width(10.dp))
                    Text(
                        text = "The planning bee is writing the issue...",
                        color = BeeMuted,
                        fontSize = 14.sp
                    )
                }
            }

            Spacer(Modifier.height(16.dp))
            OutlinedTextField(
                value = state.draftTitle,
                onValueChange = { state.draftTitle = it },
                label = { Text("Title", color = BeeMuted) },
                placeholder = { Text("[beehive] my-new-app", color = BeeMuted) },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
                colors = beeTextFieldColors()
            )
            Spacer(Modifier.height(12.dp))
            OutlinedTextField(
                value = state.draftBody,
                onValueChange = { state.draftBody = it },
                label = { Text("Body (Type, Destination, full spec)", color = BeeMuted) },
                minLines = 10,
                modifier = Modifier.fillMaxWidth(),
                colors = beeTextFieldColors()
            )

            state.draftError?.let { message ->
                Spacer(Modifier.height(12.dp))
                ErrorText(message)
            }

            state.sentIssue?.let { issue ->
                Spacer(Modifier.height(12.dp))
                Text(
                    text = "Issue #${issue.number} sent. The bees can start.",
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
                        modifier = Modifier.clickable { onOpenUrl(issue.htmlUrl) }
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

private fun transcriptOf(messages: List<ChatTurn>): String =
    messages.joinToString("\n\n") { turn ->
        val who = if (turn.role == "user") "User" else "Planning bee"
        "$who: ${turn.content}"
    }

@Composable
fun beeTextFieldColors() = OutlinedTextFieldDefaults.colors(
    focusedBorderColor = BeeYellow,
    unfocusedBorderColor = BeeBorder,
    focusedTextColor = BeeText,
    unfocusedTextColor = BeeText,
    cursorColor = BeeYellow,
    focusedContainerColor = BeePanel,
    unfocusedContainerColor = BeePanel
)
