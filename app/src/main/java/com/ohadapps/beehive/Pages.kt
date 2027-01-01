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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

private val CANONICAL_BEES = listOf("Designer", "Engineer", "Programmer", "Critic")

// --------------------------------------------------------------------- live

@Composable
fun LivePage(store: SecureStore) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current

    var run by remember { mutableStateOf<WorkflowRun?>(null) }
    var status by remember { mutableStateOf<HiveStatus?>(null) }
    var statusMissing by remember { mutableStateOf(false) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var actionMessage by remember { mutableStateOf<String?>(null) }
    var actionBusy by remember { mutableStateOf(false) }
    var confirmStop by remember { mutableStateOf(false) }
    var lastCheckedMs by remember { mutableLongStateOf(0L) }
    var nowMs by remember { mutableLongStateOf(System.currentTimeMillis()) }

    fun refresh() {
        scope.launch {
            val errors = mutableListOf<String>()
            val token = try {
                store.getGithubToken()
            } catch (e: Exception) {
                ""
            }
            try {
                run = Api.latestRun(token)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                errors.add("Workflow run: ${e.message}")
            }
            try {
                val fetched = Api.fetchStatus()
                status = fetched
                statusMissing = fetched == null
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                errors.add("status.json: ${e.message}")
            }
            error = if (errors.isEmpty()) null else errors.joinToString("\n")
            lastCheckedMs = System.currentTimeMillis()
            loading = false
        }
    }

    LaunchedEffect(Unit) {
        while (true) {
            refresh()
            delay(15_000)
        }
    }
    LaunchedEffect(Unit) {
        while (true) {
            nowMs = System.currentTimeMillis()
            delay(1000)
        }
    }

    fun runAction(action: String) {
        val current = run ?: return
        val token = try {
            store.getGithubToken()
        } catch (e: Exception) {
            ""
        }
        if (token.isBlank()) {
            actionMessage = "Add your GitHub token in Settings to stop or rerun."
            return
        }
        actionBusy = true
        actionMessage = null
        scope.launch {
            try {
                if (action == "cancel") {
                    Api.cancelRun(token, current.id)
                    actionMessage = "Stop requested for run #${current.id}."
                } else {
                    Api.rerunRun(token, current.id)
                    actionMessage = "Rerun requested for run #${current.id}."
                }
                delay(2000)
                refresh()
            } catch (e: CancellationException) {
                // ignore
            } catch (e: Exception) {
                actionMessage = e.message ?: "GitHub action failed."
            } finally {
                actionBusy = false
            }
        }
    }

    if (confirmStop) {
        AlertDialog(
            onDismissRequest = { confirmStop = false },
            containerColor = BeePanel,
            title = { Text("Stop the bees?", color = BeeText) },
            text = {
                Text(
                    "This cancels the current workflow run in Ohad-apps/beehive.",
                    color = BeeMuted
                )
            },
            confirmButton = {
                TextButton(onClick = {
                    confirmStop = false
                    runAction("cancel")
                }) {
                    Text("Stop run", color = BeeRed, fontWeight = FontWeight.Bold)
                }
            },
            dismissButton = {
                TextButton(onClick = { confirmStop = false }) {
                    Text("Keep running", color = BeeText)
                }
            }
        )
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(modifier = Modifier.weight(1f)) {
                PageTitle(
                    title = "Live",
                    subtitle = "The bees at work. Refreshes every 15 seconds" +
                        if (lastCheckedMs > 0) {
                            " - last checked ${formatClockTime(lastCheckedMs)}."
                        } else {
                            "."
                        }
                )
            }
            GhostButton(text = "Refresh") { refresh() }
        }
        Spacer(Modifier.height(14.dp))

        error?.let { message ->
            ErrorText(message)
            Spacer(Modifier.height(12.dp))
        }
        actionMessage?.let { message ->
            Text(text = message, color = BeeYellow, fontSize = 14.sp)
            Spacer(Modifier.height(12.dp))
        }

        if (loading && run == null && status == null) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                CircularProgressIndicator(
                    color = BeeYellow,
                    modifier = Modifier.size(20.dp),
                    strokeWidth = 2.dp
                )
                Spacer(Modifier.width(12.dp))
                Text("Checking the hive...", color = BeeMuted, fontSize = 15.sp)
            }
            return@Column
        }

        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            verticalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            item {
                RunPanel(
                    run = run,
                    nowMs = nowMs,
                    actionBusy = actionBusy,
                    onStop = { confirmStop = true },
                    onRerun = { runAction("rerun") },
                    onOpen = { url -> openUrl(context, url) }
                )
            }
            val currentStatus = status
            if (currentStatus != null &&
                (currentStatus.title.isNotBlank() ||
                    currentStatus.result.isNotBlank() ||
                    currentStatus.judge.isNotBlank() ||
                    currentStatus.fallbacks.isNotEmpty())
            ) {
                item {
                    Panel(modifier = Modifier.fillMaxWidth()) {
                        if (currentStatus.title.isNotBlank()) {
                            Text(
                                text = currentStatus.title,
                                color = BeeText,
                                fontSize = 16.sp,
                                fontWeight = FontWeight.Bold
                            )
                        }
                        if (currentStatus.result.isNotBlank()) {
                            Spacer(Modifier.height(6.dp))
                            Text(
                                text = "Result: ${currentStatus.result}",
                                color = BeeYellow,
                                fontSize = 14.sp,
                                lineHeight = 19.sp
                            )
                        }
                        if (currentStatus.judge.isNotBlank()) {
                            Spacer(Modifier.height(6.dp))
                            Text(
                                text = "Critic verdict: " +
                                    currentStatus.judge.take(1000),
                                color = BeeMuted,
                                fontSize = 14.sp,
                                lineHeight = 19.sp
                            )
                        }
                        for (fallback in currentStatus.fallbacks) {
                            Spacer(Modifier.height(6.dp))
                            Text(
                                text = "Fallback: $fallback",
                                color = BeeRed,
                                fontSize = 14.sp,
                                lineHeight = 19.sp
                            )
                        }
                    }
                }
            }
            item {
                val bees = mergedBees(status)
                Column {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(
                            text = "Bees",
                            color = BeeText,
                            fontSize = 18.sp,
                            fontWeight = FontWeight.Bold
                        )
                        if (statusMissing) {
                            Spacer(Modifier.width(12.dp))
                            Text(
                                text = "status.json is not published yet, " +
                                    "so bee states are unknown.",
                                color = BeeMuted,
                                fontSize = 13.sp
                            )
                        } else if (status?.updatedAt?.isNotBlank() == true) {
                            Spacer(Modifier.width(12.dp))
                            Text(
                                text = "status updated ${status?.updatedAt}",
                                color = BeeMuted,
                                fontSize = 13.sp
                            )
                        }
                    }
                    Spacer(Modifier.height(10.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(12.dp)
                    ) {
                        for (bee in bees.take(4)) {
                            BeeCard(
                                bee = bee,
                                nowMs = nowMs,
                                modifier = Modifier.weight(1f)
                            )
                        }
                    }
                    val extraBees = bees.drop(4)
                    for (bee in extraBees) {
                        Spacer(Modifier.height(12.dp))
                        BeeCard(bee = bee, nowMs = nowMs, modifier = Modifier.fillMaxWidth())
                    }
                }
            }
            val links = status?.links ?: emptyList()
            if (links.isNotEmpty()) {
                item {
                    Panel(modifier = Modifier.fillMaxWidth()) {
                        Text(
                            text = "Result links",
                            color = BeeText,
                            fontSize = 16.sp,
                            fontWeight = FontWeight.Bold
                        )
                        Spacer(Modifier.height(8.dp))
                        for ((label, url) in links) {
                            Text(
                                text = "$label: $url",
                                color = BeeYellow,
                                fontSize = 14.sp,
                                modifier = Modifier
                                    .clickable { openUrl(context, url) }
                                    .padding(vertical = 4.dp)
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun RunPanel(
    run: WorkflowRun?,
    nowMs: Long,
    actionBusy: Boolean,
    onStop: () -> Unit,
    onRerun: () -> Unit,
    onOpen: (String) -> Boolean
) {
    Panel(modifier = Modifier.fillMaxWidth()) {
        if (run == null) {
            Text(
                text = "No workflow runs yet in Ohad-apps/beehive.",
                color = BeeMuted,
                fontSize = 15.sp
            )
            return@Panel
        }
        val running = run.status == "in_progress" || run.status == "queued" ||
            run.status == "waiting" || run.status == "requested" ||
            run.status == "pending"
        val startedMs = parseIsoToMillis(run.runStartedAt.ifBlank { run.createdAt })
        val endedMs = parseIsoToMillis(run.updatedAt)
        val elapsedMs = when {
            startedMs == null -> null
            running -> nowMs - startedMs
            endedMs != null -> endedMs - startedMs
            else -> null
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(
                modifier = Modifier
                    .size(12.dp)
                    .background(stateColor(runStateLabel(run)), CircleShape)
            )
            Spacer(Modifier.width(10.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = run.name.ifBlank { "Workflow run" },
                    color = BeeText,
                    fontSize = 17.sp,
                    fontWeight = FontWeight.Bold
                )
                Text(
                    text = "Run #${run.id} - ${runStateLabel(run)}" +
                        if (elapsedMs != null) {
                            " - elapsed ${formatElapsed(elapsedMs)}"
                        } else {
                            ""
                        } +
                        if (run.headBranch.isNotBlank()) {
                            " - branch ${run.headBranch}"
                        } else {
                            ""
                        },
                    color = BeeMuted,
                    fontSize = 14.sp
                )
            }
            if (run.htmlUrl.isNotBlank()) {
                GhostButton(text = "Open run") { onOpen(run.htmlUrl) }
                Spacer(Modifier.width(8.dp))
            }
            if (running) {
                GhostButton(
                    text = if (actionBusy) "Stopping..." else "Stop",
                    enabled = !actionBusy,
                    textColor = BeeRed
                ) { onStop() }
            } else {
                BeeButton(
                    text = if (actionBusy) "Rerunning..." else "Rerun",
                    enabled = !actionBusy
                ) { onRerun() }
            }
        }
    }
}

private fun runStateLabel(run: WorkflowRun): String =
    if (run.status == "completed" && run.conclusion.isNotBlank()) {
        run.conclusion
    } else {
        run.status.ifBlank { "unknown" }
    }

private fun mergedBees(status: HiveStatus?): List<BeeStatus> {
    val parsed = status?.bees ?: emptyList()
    val merged = CANONICAL_BEES.map { name ->
        parsed.firstOrNull { it.name.equals(name, ignoreCase = true) }
            ?: BeeStatus(
                name = name,
                state = "unknown",
                detail = "",
                startedAt = "",
                updatedAt = "",
                thinking = ""
            )
    }
    val extras = parsed.filter { bee ->
        CANONICAL_BEES.none { it.equals(bee.name, ignoreCase = true) }
    }
    return merged + extras
}

private fun stateColor(state: String): Color {
    val s = state.lowercase()
    return when {
        s.contains("fail") || s.contains("error") || s.contains("cancel") -> BeeRed
        s.contains("success") || s.contains("done") || s.contains("complete") ||
            s.contains("pass") || s.contains("finished") -> BeeGreen
        s.contains("work") || s.contains("run") || s.contains("think") ||
            s.contains("progress") || s.contains("active") -> BeeYellow
        else -> BeeMuted
    }
}

@Composable
private fun BeeCard(bee: BeeStatus, nowMs: Long, modifier: Modifier = Modifier) {
    var showThinking by remember(bee.name) { mutableStateOf(false) }
    val startedMs = parseIsoToMillis(bee.startedAt)
    Panel(modifier = modifier) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            HexagonLogo(modifier = Modifier.size(24.dp))
            Spacer(Modifier.width(8.dp))
            Text(
                text = bee.name,
                color = BeeText,
                fontSize = 16.sp,
                fontWeight = FontWeight.Bold
            )
        }
        Spacer(Modifier.height(10.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(
                modifier = Modifier
                    .size(10.dp)
                    .background(stateColor(bee.state), CircleShape)
            )
            Spacer(Modifier.width(8.dp))
            Text(
                text = bee.state,
                color = stateColor(bee.state),
                fontSize = 14.sp,
                fontWeight = FontWeight.Bold
            )
            if (startedMs != null) {
                Spacer(Modifier.width(8.dp))
                Text(
                    text = formatElapsed(nowMs - startedMs),
                    color = BeeMuted,
                    fontSize = 13.sp
                )
            } else if (bee.seconds > 0) {
                Spacer(Modifier.width(8.dp))
                Text(
                    text = formatElapsed((bee.seconds * 1000).toLong()),
                    color = BeeMuted,
                    fontSize = 13.sp
                )
            }
        }
        if (bee.detail.isNotBlank()) {
            Spacer(Modifier.height(8.dp))
            Text(
                text = bee.detail.take(500),
                color = BeeText,
                fontSize = 14.sp,
                lineHeight = 19.sp
            )
        }
        if (bee.thinking.isNotBlank()) {
            Spacer(Modifier.height(10.dp))
            Text(
                text = if (showThinking) {
                    "Thinking log (hide)"
                } else {
                    "Thinking log (show)"
                },
                color = BeeYellow,
                fontSize = 13.sp,
                fontWeight = FontWeight.Bold,
                modifier = Modifier.clickable { showThinking = !showThinking }
            )
            if (showThinking) {
                Spacer(Modifier.height(6.dp))
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(160.dp)
                        .background(BeeBlack, RoundedCornerShape(8.dp))
                        .border(1.dp, BeeBorder, RoundedCornerShape(8.dp))
                        .padding(10.dp)
                ) {
                    SelectionContainer {
                        Text(
                            text = bee.thinking.take(2000),
                            color = BeeMuted,
                            fontSize = 12.sp,
                            lineHeight = 16.sp,
                            modifier = Modifier.verticalScroll(rememberScrollState())
                        )
                    }
                }
            }
        }
    }
}

// ----------------------------------------------------------------- projects

@Composable
fun ProjectsPage(local: LocalStore) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var projects by remember { mutableStateOf<List<ProjectItem>?>(null) }
    var missing by remember { mutableStateOf(false) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }

    fun refresh() {
        loading = true
        scope.launch {
            try {
                val fetched = Api.fetchProjects()
                projects = fetched ?: emptyList()
                missing = fetched == null
                error = null
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                error = e.message ?: "Could not load projects.json."
            } finally {
                loading = false
            }
        }
    }

    LaunchedEffect(Unit) { refresh() }

    Column(modifier = Modifier.fillMaxSize()) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(modifier = Modifier.weight(1f)) {
                PageTitle(
                    title = "Projects",
                    subtitle = "Apps the bees have built, from projects.json in Ohad-apps/beehive."
                )
            }
            GhostButton(text = "Refresh") { refresh() }
        }
        Spacer(Modifier.height(14.dp))
        LessonsPanel(local = local)
        Spacer(Modifier.height(14.dp))

        error?.let { message ->
            ErrorText(message)
            Spacer(Modifier.height(12.dp))
        }

        when {
            loading && projects == null -> {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    CircularProgressIndicator(
                        color = BeeYellow,
                        modifier = Modifier.size(20.dp),
                        strokeWidth = 2.dp
                    )
                    Spacer(Modifier.width(12.dp))
                    Text("Loading projects...", color = BeeMuted, fontSize = 15.sp)
                }
            }
            missing -> {
                Panel(modifier = Modifier.fillMaxWidth()) {
                    Text(
                        text = "projects.json is not published yet. " +
                            "Projects will appear here after the first build.",
                        color = BeeMuted,
                        fontSize = 15.sp,
                        lineHeight = 21.sp
                    )
                }
            }
            projects.isNullOrEmpty() -> {
                Panel(modifier = Modifier.fillMaxWidth()) {
                    Text(
                        text = "No projects yet. Plan one in Chat and send the issue.",
                        color = BeeMuted,
                        fontSize = 15.sp
                    )
                }
            }
            else -> {
                LazyColumn(
                    modifier = Modifier.fillMaxSize(),
                    verticalArrangement = Arrangement.spacedBy(12.dp)
                ) {
                    items(projects ?: emptyList()) { project ->
                        Panel(modifier = Modifier.fillMaxWidth()) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                HexagonLogo(modifier = Modifier.size(26.dp))
                                Spacer(Modifier.width(12.dp))
                                Text(
                                    text = project.name,
                                    color = BeeText,
                                    fontSize = 18.sp,
                                    fontWeight = FontWeight.Bold
                                )
                                if (project.unjudged) {
                                    Spacer(Modifier.width(12.dp))
                                    Box(
                                        modifier = Modifier
                                            .background(
                                                BeeYellow,
                                                RoundedCornerShape(6.dp)
                                            )
                                            .padding(
                                                horizontal = 8.dp,
                                                vertical = 3.dp
                                            )
                                    ) {
                                        Text(
                                            text = "UNJUDGED",
                                            color = Color.Black,
                                            fontSize = 11.sp,
                                            fontWeight = FontWeight.Bold
                                        )
                                    }
                                }
                            }
                            if (project.site.isNotBlank()) {
                                Spacer(Modifier.height(8.dp))
                                Text(
                                    text = "Site: ${project.site}",
                                    color = BeeYellow,
                                    fontSize = 14.sp,
                                    modifier = Modifier.clickable {
                                        openUrl(context, project.site)
                                    }
                                )
                            }
                            if (project.repo.isNotBlank()) {
                                Spacer(Modifier.height(4.dp))
                                Text(
                                    text = "Repo: ${project.repo}",
                                    color = BeeYellow,
                                    fontSize = 14.sp,
                                    modifier = Modifier.clickable {
                                        openUrl(context, project.repo)
                                    }
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

// ----------------------------------------------------------------- settings

@Composable
fun SettingsPage(store: SecureStore, local: LocalStore) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
    ) {
        PageTitle(
            title = "Settings",
            subtitle = "Keys are stored encrypted on this tablet only " +
                "(Android Keystore). They are never logged."
        )
        Spacer(Modifier.height(18.dp))
        SecretField(
            title = "NVIDIA API key",
            hint = "Used for the planning bee chat (Nemotron 3 Ultra).",
            loadMasked = { masked(store.getNvidiaKey()) },
            onSave = { store.setNvidiaKey(it) },
            onDelete = { store.deleteNvidiaKey() }
        )
        Spacer(Modifier.height(16.dp))
        ConstitutionField(local = local)
        Spacer(Modifier.height(16.dp))
        LessonsPanel(local = local)
        Spacer(Modifier.height(16.dp))
        SecretField(
            title = "GitHub token",
            hint = "Used to send issues and to stop/rerun workflow runs. " +
                "Use a fine-grained token scoped to Ohad-apps/beehive with " +
                "Issues and Actions read/write.",
            loadMasked = { masked(store.getGithubToken()) },
            onSave = { store.setGithubToken(it) },
            onDelete = { store.deleteGithubToken() }
        )
    }
}

private fun masked(value: String): String =
    if (value.isBlank()) {
        "Not saved"
    } else {
        "Saved: \u2022\u2022\u2022\u2022" + value.takeLast(4)
    }

@Composable
private fun SecretField(
    title: String,
    hint: String,
    loadMasked: () -> String,
    onSave: (String) -> Unit,
    onDelete: () -> Unit
) {
    var input by remember(title) { mutableStateOf("") }
    var savedLabel by remember(title) {
        mutableStateOf(
            try {
                loadMasked()
            } catch (e: Exception) {
                "Could not read saved value: ${e.message}"
            }
        )
    }
    var message by remember(title) { mutableStateOf<String?>(null) }
    var messageIsError by remember(title) { mutableStateOf(false) }

    Panel(modifier = Modifier.fillMaxWidth()) {
        Text(
            text = title,
            color = BeeText,
            fontSize = 17.sp,
            fontWeight = FontWeight.Bold
        )
        Spacer(Modifier.height(4.dp))
        Text(text = hint, color = BeeMuted, fontSize = 13.sp, lineHeight = 18.sp)
        Spacer(Modifier.height(6.dp))
        Text(text = savedLabel, color = BeeYellow, fontSize = 14.sp)
        Spacer(Modifier.height(12.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(
                value = input,
                onValueChange = { input = it },
                label = { Text("Paste new value to save or replace", color = BeeMuted) },
                singleLine = true,
                visualTransformation = PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(
                    keyboardType = KeyboardType.Password,
                    autoCorrectEnabled = false
                ),
                modifier = Modifier.weight(1f),
                colors = beeTextFieldColors()
            )
            Spacer(Modifier.width(10.dp))
            BeeButton(text = "Save", enabled = input.isNotBlank()) {
                try {
                    onSave(input)
                    input = ""
                    savedLabel = loadMasked()
                    message = "Saved."
                    messageIsError = false
                } catch (e: Exception) {
                    message = "Save failed: ${e.message}"
                    messageIsError = true
                }
            }
            Spacer(Modifier.width(8.dp))
            GhostButton(text = "Delete", textColor = BeeRed) {
                try {
                    onDelete()
                    input = ""
                    savedLabel = loadMasked()
                    message = "Deleted."
                    messageIsError = false
                } catch (e: Exception) {
                    message = "Delete failed: ${e.message}"
                    messageIsError = true
                }
            }
        }
        message?.let { text ->
            Spacer(Modifier.height(10.dp))
            if (messageIsError) {
                ErrorText(text)
            } else {
                Text(text = text, color = BeeGreen, fontSize = 14.sp)
            }
        }
    }
}


// ------------------------------------------------- constitution and lessons

@Composable
private fun ConstitutionField(local: LocalStore) {
    var text by remember { mutableStateOf(local.getConstitution()) }
    var message by remember { mutableStateOf<String?>(null) }
    Panel(modifier = Modifier.fillMaxWidth()) {
        Text(
            "Constitution (standing preferences)",
            color = BeeText,
            fontSize = 17.sp,
            fontWeight = FontWeight.Bold
        )
        Spacer(Modifier.height(4.dp))
        Text(
            "Injected into the planning bee and every issue. " +
                "One page max; short and concrete beats long.",
            color = BeeMuted,
            fontSize = 13.sp,
            lineHeight = 18.sp
        )
        Spacer(Modifier.height(12.dp))
        OutlinedTextField(
            value = text,
            onValueChange = { text = it },
            minLines = 4,
            modifier = Modifier.fillMaxWidth(),
            colors = beeTextFieldColors()
        )
        Spacer(Modifier.height(10.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            BeeButton(text = "Save constitution") {
                local.setConstitution(text)
                message = "Saved."
            }
            Spacer(Modifier.width(8.dp))
            GhostButton(text = "Reset to default") {
                text = DEFAULT_CONSTITUTION
                local.setConstitution(DEFAULT_CONSTITUTION)
                message = "Reset."
            }
            message?.let {
                Spacer(Modifier.width(12.dp))
                Text(it, color = BeeGreen, fontSize = 14.sp)
            }
        }
    }
}

@Composable
private fun LessonsPanel(local: LocalStore) {
    var lessons by remember { mutableStateOf(local.listLessons()) }
    var editingProject by remember { mutableStateOf<String?>(null) }
    var editText by remember { mutableStateOf("") }
    if (lessons.isEmpty()) return
    Panel(modifier = Modifier.fillMaxWidth()) {
        Text(
            "Project lessons (planning only)",
            color = BeeText,
            fontSize = 16.sp,
            fontWeight = FontWeight.Bold
        )
        Spacer(Modifier.height(4.dp))
        Text(
            "One line per project, fed to the planning bee next time. " +
                "Never injected to the builder bees.",
            color = BeeMuted,
            fontSize = 13.sp,
            lineHeight = 18.sp
        )
        for (lesson in lessons) {
            Spacer(Modifier.height(10.dp))
            if (editingProject == lesson.project) {
                OutlinedTextField(
                    value = editText,
                    onValueChange = { editText = it },
                    label = { Text(lesson.project, color = BeeMuted) },
                    minLines = 2,
                    modifier = Modifier.fillMaxWidth(),
                    colors = beeTextFieldColors()
                )
                Spacer(Modifier.height(8.dp))
                Row {
                    BeeButton(text = "Save lesson") {
                        local.updateLesson(lesson.project, editText)
                        lessons = local.listLessons()
                        editingProject = null
                    }
                    Spacer(Modifier.width(8.dp))
                    GhostButton(text = "Cancel") { editingProject = null }
                }
            } else {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            lesson.project,
                            color = BeeYellow,
                            fontSize = 14.sp,
                            fontWeight = FontWeight.Bold
                        )
                        Text(
                            lesson.lesson,
                            color = BeeMuted,
                            fontSize = 13.sp,
                            lineHeight = 18.sp
                        )
                    }
                    GhostButton(text = "Edit") {
                        editingProject = lesson.project
                        editText = lesson.lesson
                    }
                    Spacer(Modifier.width(8.dp))
                    GhostButton(text = "Delete", textColor = BeeRed) {
                        local.deleteLesson(lesson.project)
                        lessons = local.listLessons()
                    }
                }
            }
        }
    }
}
