package com.ohadapps.beehive

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.view.WindowCompat
import java.text.SimpleDateFormat
import java.util.Locale
import java.util.TimeZone
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

// Dark-first black / yellow / grey, Gemini/Claude feel: true black
// stage, one yellow accent, flat neutral surfaces. No gradients, no
// glow, no card borders. Light stays secondary: the rail stays black
// and yellow deepens to amber for contrast on white.
data class BeePalette(
    val yellow: Color,
    val background: Color,
    val panel: Color,
    val panelAlt: Color,
    val border: Color,
    val text: Color,
    val muted: Color,
    val red: Color,
    val green: Color,
    val onYellow: Color,
    val onYellowMuted: Color,
    val pickBg: Color,
    val codeBg: Color,
    val railBg: Color,
    val railText: Color,
    val railMuted: Color,
    val railSelected: Color,
    val disabledContainer: Color,
    val isLight: Boolean
)

private val DarkPalette = BeePalette(
    yellow = Color(0xFFFFC400),
    background = Color(0xFF000000),
    panel = Color(0xFF131314),
    panelAlt = Color(0xFF1E1F20),
    border = Color(0xFF2E2F30),
    text = Color(0xFFF5F5F4),
    muted = Color(0xFFA8A8A6),
    red = Color(0xFFE57373),
    green = Color(0xFF7BC47F),
    onYellow = Color.Black,
    onYellowMuted = Color(0xFF5A4500),
    pickBg = Color(0xFF2B2408),
    codeBg = Color(0xFF0A0A0A),
    railBg = Color(0xFF000000),
    railText = Color(0xFFF2F2F2),
    railMuted = Color(0xFF9E9E9E),
    railSelected = Color(0xFF1E1F20),
    disabledContainer = Color(0xFF2E2A18),
    isLight = false
)

private val LightPalette = BeePalette(
    yellow = Color(0xFF96600A),
    background = Color(0xFFFAFAF9),
    panel = Color(0xFFFFFFFF),
    panelAlt = Color(0xFFF0F0EE),
    border = Color(0xFFE3E3DF),
    text = Color(0xFF161616),
    muted = Color(0xFF595959),
    red = Color(0xFFB3261E),
    green = Color(0xFF2E7D32),
    onYellow = Color.White,
    onYellowMuted = Color(0xFFFFE9B8),
    pickBg = Color(0xFFFFF3D6),
    codeBg = Color(0xFFEFE9DC),
    railBg = Color(0xFF0A0A0A),
    railText = Color(0xFFF2F2F2),
    railMuted = Color(0xFF9E9E9E),
    railSelected = Color(0xFF1E1F20),
    disabledContainer = Color(0xFFE8E4D8),
    isLight = true
)

/**
 * The active palette, swapped once at theme level by [BeehiveTheme].
 * The Bee* color tokens below are getters over this snapshot state, so
 * every existing call site (chat, pages, markdown) becomes theme-aware
 * without changing, and reading a token in composition subscribes that
 * composable to palette changes.
 */
object BeeThemeState {
    var palette by mutableStateOf(DarkPalette)
        internal set
}

val BeeYellow: Color get() = BeeThemeState.palette.yellow
/** Page background. Named BeeBlack from the dark-only era; flips in light mode. */
val BeeBlack: Color get() = BeeThemeState.palette.background
val BeePanel: Color get() = BeeThemeState.palette.panel
val BeePanelAlt: Color get() = BeeThemeState.palette.panelAlt
val BeeBorder: Color get() = BeeThemeState.palette.border
val BeeText: Color get() = BeeThemeState.palette.text
val BeeMuted: Color get() = BeeThemeState.palette.muted
val BeeRed: Color get() = BeeThemeState.palette.red
val BeeGreen: Color get() = BeeThemeState.palette.green
val BeeOnYellow: Color get() = BeeThemeState.palette.onYellow
val BeeOnYellowMuted: Color get() = BeeThemeState.palette.onYellowMuted
val BeePickBg: Color get() = BeeThemeState.palette.pickBg
val BeeCodeBg: Color get() = BeeThemeState.palette.codeBg

@Composable
fun BeehiveTheme(
    mode: ThemeMode = ThemeMode.SYSTEM,
    content: @Composable () -> Unit
) {
    val systemDark = isSystemInDarkTheme()
    val light = when (mode) {
        ThemeMode.LIGHT -> true
        ThemeMode.DARK -> false
        ThemeMode.SYSTEM -> !systemDark
    }
    val palette = if (light) LightPalette else DarkPalette
    // Swap before MaterialTheme/content read any token, so the first
    // frame already uses the right palette. BeehiveTheme itself does
    // not read BeeThemeState, so this write cannot loop.
    if (BeeThemeState.palette != palette) {
        BeeThemeState.palette = palette
    }
    val view = LocalView.current
    SideEffect {
        val window = (view.context as? Activity)?.window
        if (window != null) {
            val controller = WindowCompat.getInsetsController(window, view)
            controller.isAppearanceLightStatusBars = light
            controller.isAppearanceLightNavigationBars = light
        }
    }
    val scheme = if (light) {
        lightColorScheme(
            primary = palette.yellow,
            onPrimary = palette.onYellow,
            secondary = palette.yellow,
            onSecondary = palette.onYellow,
            background = palette.background,
            onBackground = palette.text,
            surface = palette.panel,
            onSurface = palette.text,
            surfaceVariant = palette.panelAlt,
            onSurfaceVariant = palette.muted,
            outline = palette.border,
            error = palette.red,
            onError = palette.onYellow
        )
    } else {
        darkColorScheme(
            primary = palette.yellow,
            onPrimary = palette.onYellow,
            secondary = palette.yellow,
            onSecondary = palette.onYellow,
            background = palette.background,
            onBackground = palette.text,
            surface = palette.panel,
            onSurface = palette.text,
            surfaceVariant = palette.panelAlt,
            onSurfaceVariant = palette.muted,
            outline = palette.border,
            error = palette.red,
            onError = palette.onYellow
        )
    }
    val typography = Typography(
        displayLarge = TextStyle(
            fontFamily = FontFamily.Default,
            fontWeight = FontWeight.Normal,
            fontSize = 44.sp,
            lineHeight = 52.sp,
            letterSpacing = (-0.5).sp
        ),
        headlineMedium = TextStyle(
            fontFamily = FontFamily.Default,
            fontWeight = FontWeight.SemiBold,
            fontSize = 26.sp,
            lineHeight = 32.sp,
            letterSpacing = (-0.3).sp
        ),
        titleMedium = TextStyle(
            fontFamily = FontFamily.Default,
            fontWeight = FontWeight.SemiBold,
            fontSize = 16.sp,
            lineHeight = 22.sp
        ),
        bodyLarge = TextStyle(
            fontFamily = FontFamily.Default,
            fontSize = 16.sp,
            lineHeight = 24.sp
        ),
        bodyMedium = TextStyle(
            fontFamily = FontFamily.Default,
            fontSize = 14.sp,
            lineHeight = 20.sp
        ),
        labelLarge = TextStyle(
            fontFamily = FontFamily.Default,
            fontWeight = FontWeight.SemiBold,
            fontSize = 14.sp,
            lineHeight = 20.sp
        )
    )
    MaterialTheme(
        colorScheme = scheme,
        typography = typography,
        content = content
    )
}

enum class Page(val label: String) {
    Chat("Chat"),
    Live("Live"),
    Projects("Projects"),
    Settings("Settings")
}

@Composable
fun BeehiveApp(
    store: SecureStore,
    local: LocalStore,
    demo: Boolean = false,
    demoPanel: String? = null,
    requestedPage: Page? = null,
    requestSignal: Int = 0,
    newChatSignal: Int = 0
) {
    var page by remember { mutableStateOf(Page.Chat) }
    var themeMode by remember { mutableStateOf(local.getThemeMode()) }
    // Chat state lives here so switching pages does not lose the conversation.
    val chatState = remember {
        ChatUiState().also {
            when {
                demoPanel == "draft" -> seedDemoDraft(it, withError = false)
                demoPanel == "draft-error" ->
                    seedDemoDraft(it, withError = true)
                demo -> seedDemoChat(it)
            }
        }
    }

    // Notification tap / app shortcut navigation.
    LaunchedEffect(requestSignal) {
        if (requestSignal > 0) {
            requestedPage?.let { page = it }
        }
    }
    LaunchedEffect(newChatSignal) {
        if (newChatSignal > 0) page = Page.Chat
    }

    BeehiveTheme(mode = themeMode) {
        Surface(modifier = Modifier.fillMaxSize(), color = BeeBlack) {
            Row(modifier = Modifier.fillMaxSize()) {
                LeftRail(page = page, onSelect = { page = it })
                Box(
                    modifier = Modifier
                        .weight(1f)
                        .fillMaxHeight()
                        .padding(start = 28.dp, end = 28.dp, top = 22.dp, bottom = 22.dp)
                ) {
                    AnimatedContent(
                        targetState = page,
                        transitionSpec = {
                            (fadeIn(tween(220)) +
                                slideInHorizontally(tween(220)) { it / 24 })
                                .togetherWith(
                                    fadeOut(tween(160)) +
                                        slideOutHorizontally(tween(160)) {
                                            -it / 24
                                        }
                                )
                        },
                        label = "page"
                    ) { current ->
                        when (current) {
                            Page.Chat -> ChatPage(
                                store = store,
                                local = local,
                                state = chatState,
                                newChatSignal = newChatSignal
                            )
                            Page.Live -> LivePage(store = store, local = local)
                            Page.Projects -> ProjectsPage(local = local)
                            Page.Settings -> SettingsPage(
                                store = store,
                                local = local,
                                themeMode = themeMode,
                                onThemeModeChange = { mode ->
                                    themeMode = mode
                                    local.setThemeMode(mode)
                                }
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun LeftRail(page: Page, onSelect: (Page) -> Unit) {
    val palette = BeeThemeState.palette
    Column(
        modifier = Modifier
            .width(148.dp)
            .fillMaxHeight()
            .background(palette.railBg)
            .padding(horizontal = 14.dp, vertical = 22.dp)
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            HexagonLogo(modifier = Modifier.size(30.dp), color = Color(0xFFFFC400))
            Spacer(Modifier.width(10.dp))
            Text(
                text = "beehive",
                color = palette.railText,
                fontSize = 20.sp,
                fontWeight = FontWeight.Bold
            )
        }
        Spacer(Modifier.height(36.dp))
        for (item in Page.entries) {
            NavItem(
                label = item.label,
                selected = item == page,
                onClick = { onSelect(item) }
            )
            Spacer(Modifier.height(6.dp))
        }
        Spacer(Modifier.weight(1f))
        Text(
            text = "Nemotron 3 Ultra",
            color = palette.railMuted,
            fontSize = 11.sp,
            lineHeight = 15.sp
        )
        Spacer(Modifier.height(6.dp))
        Text(text = "v0.4.0", color = palette.railMuted, fontSize = 11.sp)
    }
}

@Composable
private fun NavItem(label: String, selected: Boolean, onClick: () -> Unit) {
    val palette = BeeThemeState.palette
    val haptics = LocalHapticFeedback.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .heightIn(min = 48.dp)
            .background(
                if (selected) palette.railSelected else Color.Transparent,
                RoundedCornerShape(999.dp)
            )
            .semantics {
                this.selected = selected
                contentDescription = "$label page"
            }
            .clickable(role = Role.Tab) {
                haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                onClick()
            }
            .padding(vertical = 12.dp, horizontal = 14.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Box(
            modifier = Modifier
                .size(7.dp)
                .background(
                    // Rail stays black in both themes, so the selected
                    // marker keeps the bright hive yellow.
                    if (selected) Color(0xFFFFC400) else palette.border,
                    RoundedCornerShape(999.dp)
                )
        )
        Spacer(Modifier.width(12.dp))
        Text(
            text = label,
            color = if (selected) Color(0xFFFFC400) else palette.railText,
            fontSize = 16.sp,
            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal
        )
    }
}

@Composable
fun HexagonLogo(
    modifier: Modifier = Modifier,
    contentDescription: String? = "beehive logo",
    color: Color = BeeYellow
) {
    val described = if (contentDescription == null) {
        modifier.clearAndSetSemantics { }
    } else {
        modifier.semantics { this.contentDescription = contentDescription }
    }
    Canvas(modifier = described) {
        val cx = size.width / 2f
        val cy = size.height / 2f
        val radius = size.minDimension / 2f - 2f
        val path = Path()
        for (i in 0 until 6) {
            val angle = PI / 3.0 * i - PI / 2.0
            val x = cx + (radius * cos(angle)).toFloat()
            val y = cy + (radius * sin(angle)).toFloat()
            if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
        }
        path.close()
        drawPath(path = path, color = color, style = Stroke(width = 3f))
        drawCircle(color = color, radius = radius * 0.22f, center = Offset(cx, cy))
    }
}

// ---------------------------------------------------------- shared widgets

@Composable
fun Panel(
    modifier: Modifier = Modifier,
    content: @Composable () -> Unit
) {
    Column(
        modifier = modifier
            .background(BeePanel, RoundedCornerShape(24.dp))
            .padding(20.dp)
    ) {
        content()
    }
}

@Composable
fun BeeButton(
    text: String,
    enabled: Boolean = true,
    onClick: () -> Unit
) {
    val haptics = LocalHapticFeedback.current
    Button(
        onClick = {
            haptics.performHapticFeedback(HapticFeedbackType.LongPress)
            onClick()
        },
        enabled = enabled,
        modifier = Modifier.heightIn(min = 48.dp),
        colors = ButtonDefaults.buttonColors(
            containerColor = BeeYellow,
            contentColor = BeeOnYellow,
            disabledContainerColor = BeeThemeState.palette.disabledContainer,
            disabledContentColor = BeeMuted
        ),
        shape = RoundedCornerShape(999.dp)
    ) {
        Text(text = text, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
fun GhostButton(
    text: String,
    enabled: Boolean = true,
    textColor: Color = BeeText,
    onClick: () -> Unit
) {
    val haptics = LocalHapticFeedback.current
    Button(
        onClick = {
            haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
            onClick()
        },
        enabled = enabled,
        modifier = Modifier.heightIn(min = 48.dp),
        shape = RoundedCornerShape(999.dp),
        colors = ButtonDefaults.buttonColors(
            containerColor = BeePanelAlt,
            contentColor = textColor,
            disabledContainerColor = BeePanel,
            disabledContentColor = BeeMuted
        )
    ) {
        Text(text = text, color = if (enabled) textColor else BeeMuted)
    }
}

@Composable
fun ChoiceChip(label: String, selected: Boolean, onClick: () -> Unit) {
    val haptics = LocalHapticFeedback.current
    Box(
        modifier = Modifier
            .heightIn(min = 48.dp)
            .background(
                if (selected) BeeYellow else BeePanelAlt,
                RoundedCornerShape(999.dp)
            )
            .semantics {
                this.selected = selected
                contentDescription = label
            }
            .clickable(role = Role.RadioButton) {
                haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                onClick()
            }
            .padding(horizontal = 16.dp, vertical = 12.dp),
        contentAlignment = Alignment.Center
    ) {
        Text(
            text = label,
            color = if (selected) BeeOnYellow else BeeText,
            fontSize = 14.sp,
            fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal
        )
    }
}

@Composable
fun ErrorText(message: String) {
    Text(text = message, color = BeeRed, fontSize = 14.sp, lineHeight = 19.sp)
}

@Composable
fun PageTitle(title: String, subtitle: String) {
    Text(
        text = title,
        color = BeeText,
        style = MaterialTheme.typography.headlineMedium,
        modifier = Modifier.semantics { contentDescription = title }
    )
    if (subtitle.isNotBlank()) {
        Spacer(Modifier.height(6.dp))
        Text(
            text = subtitle,
            color = BeeMuted,
            fontSize = 14.sp,
            lineHeight = 20.sp
        )
    }
}

/** Pulsing placeholder panel shown while a page loads its first data. */
@Composable
fun SkeletonPanel(
    modifier: Modifier = Modifier,
    lines: Int = 3,
    label: String = "Loading"
) {
    val transition = rememberInfiniteTransition(label = "skeleton")
    val alpha by transition.animateFloat(
        initialValue = 0.35f,
        targetValue = 0.85f,
        animationSpec = infiniteRepeatable(
            animation = tween(700),
            repeatMode = RepeatMode.Reverse
        ),
        label = "skeletonAlpha"
    )
    Panel(
        modifier = modifier.semantics { contentDescription = label }
    ) {
        for (i in 0 until lines) {
            Box(
                modifier = Modifier
                    .fillMaxWidth(if (i == lines - 1) 0.55f else 0.9f)
                    .height(16.dp)
                    .graphicsLayer { this.alpha = alpha }
                    .background(BeePanelAlt, RoundedCornerShape(999.dp))
            )
            if (i < lines - 1) Spacer(Modifier.height(12.dp))
        }
    }
}

/** Friendly empty state: what is missing and what to do next. */
@Composable
fun EmptyState(
    title: String,
    body: String,
    modifier: Modifier = Modifier,
    actionLabel: String? = null,
    onAction: (() -> Unit)? = null
) {
    Panel(modifier = modifier.fillMaxWidth()) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            HexagonLogo(
                modifier = Modifier.size(28.dp),
                contentDescription = null
            )
            Spacer(Modifier.width(12.dp))
            Text(
                text = title,
                color = BeeText,
                fontSize = 17.sp,
                fontWeight = FontWeight.Bold
            )
        }
        Spacer(Modifier.height(8.dp))
        Text(
            text = body,
            color = BeeMuted,
            fontSize = 15.sp,
            lineHeight = 21.sp
        )
        if (actionLabel != null && onAction != null) {
            Spacer(Modifier.height(14.dp))
            BeeButton(text = actionLabel) { onAction() }
        }
    }
}

// ------------------------------------------------------------- misc helpers

fun openUrl(context: Context, url: String): Boolean {
    return try {
        context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
        true
    } catch (e: Exception) {
        false
    }
}

/** Parses GitHub-style ISO-8601 timestamps. Returns null when unparseable. */
fun parseIsoToMillis(value: String): Long? {
    if (value.isBlank()) return null
    val patterns = listOf(
        "yyyy-MM-dd'T'HH:mm:ss'Z'",
        "yyyy-MM-dd'T'HH:mm:ss.SSS'Z'",
        "yyyy-MM-dd'T'HH:mm:ssXXX",
        "yyyy-MM-dd'T'HH:mm:ss.SSSXXX"
    )
    for (pattern in patterns) {
        try {
            val format = SimpleDateFormat(pattern, Locale.US)
            format.timeZone = TimeZone.getTimeZone("UTC")
            return format.parse(value)?.time
        } catch (ignored: Exception) {
            // try the next pattern
        }
    }
    return null
}

fun formatElapsed(elapsedMs: Long): String {
    val totalSeconds = (elapsedMs / 1000).coerceAtLeast(0)
    val hours = totalSeconds / 3600
    val minutes = (totalSeconds % 3600) / 60
    val seconds = totalSeconds % 60
    return if (hours > 0) {
        String.format(Locale.US, "%dh %02dm %02ds", hours, minutes, seconds)
    } else if (minutes > 0) {
        String.format(Locale.US, "%dm %02ds", minutes, seconds)
    } else {
        String.format(Locale.US, "%ds", seconds)
    }
}

fun formatClockTime(millis: Long): String {
    val format = SimpleDateFormat("HH:mm:ss", Locale.US)
    return format.format(java.util.Date(millis))
}
