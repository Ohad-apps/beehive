package com.ohadapps.beehive

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.text.SimpleDateFormat
import java.util.Locale
import java.util.TimeZone
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

// Yellow on black / dark grey. Flat colors only: no gradients, no glow.
val BeeYellow = Color(0xFFFFC400)
val BeeBlack = Color(0xFF0A0A0A)
val BeePanel = Color(0xFF141414)
val BeePanelAlt = Color(0xFF1E1E1E)
val BeeBorder = Color(0xFF2A2A2A)
val BeeText = Color(0xFFF2F2F2)
val BeeMuted = Color(0xFF9E9E9E)
val BeeRed = Color(0xFFE57373)
val BeeGreen = Color(0xFF7BC47F)

@Composable
fun BeehiveTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = BeeYellow,
            onPrimary = Color.Black,
            secondary = BeeYellow,
            onSecondary = Color.Black,
            background = BeeBlack,
            onBackground = BeeText,
            surface = BeePanel,
            onSurface = BeeText,
            surfaceVariant = BeePanelAlt,
            onSurfaceVariant = BeeMuted,
            outline = BeeBorder,
            error = BeeRed,
            onError = Color.Black
        ),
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
fun BeehiveApp(store: SecureStore, local: LocalStore, demo: Boolean = false) {
    var page by remember { mutableStateOf(Page.Chat) }
    // Chat state lives here so switching pages does not lose the conversation.
    val chatState = remember {
        ChatUiState().also { if (demo) seedDemoChat(it) }
    }

    Surface(modifier = Modifier.fillMaxSize(), color = BeeBlack) {
        Row(modifier = Modifier.fillMaxSize()) {
            LeftRail(page = page, onSelect = { page = it })
            Box(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxHeight()
                    .padding(20.dp)
            ) {
                when (page) {
                    Page.Chat -> ChatPage(store = store, local = local, state = chatState)
                    Page.Live -> LivePage(store = store)
                    Page.Projects -> ProjectsPage(local = local)
                    Page.Settings -> SettingsPage(store = store, local = local)
                }
            }
        }
    }
}

@Composable
private fun LeftRail(page: Page, onSelect: (Page) -> Unit) {
    Column(
        modifier = Modifier
            .width(156.dp)
            .fillMaxHeight()
            .background(Color(0xFF111111))
            .padding(horizontal = 12.dp, vertical = 18.dp)
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            HexagonLogo(modifier = Modifier.size(30.dp))
            Spacer(Modifier.width(10.dp))
            Text(
                text = "beehive",
                color = BeeText,
                fontSize = 20.sp,
                fontWeight = FontWeight.Bold
            )
        }
        Spacer(Modifier.height(6.dp))
        Text(
            text = "bee software factory",
            color = BeeMuted,
            fontSize = 11.sp
        )
        Spacer(Modifier.height(28.dp))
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
            text = "Planning bee:\nNemotron 3 Ultra",
            color = BeeMuted,
            fontSize = 11.sp,
            lineHeight = 15.sp
        )
        Spacer(Modifier.height(8.dp))
        Text(text = "v0.2.0", color = BeeMuted, fontSize = 11.sp)
    }
}

@Composable
private fun NavItem(label: String, selected: Boolean, onClick: () -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .background(
                if (selected) BeePanelAlt else Color.Transparent,
                RoundedCornerShape(8.dp)
            )
            .clickable { onClick() }
            .padding(vertical = 12.dp, horizontal = 10.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Box(
            modifier = Modifier
                .width(4.dp)
                .height(20.dp)
                .background(
                    if (selected) BeeYellow else Color.Transparent,
                    RoundedCornerShape(2.dp)
                )
        )
        Spacer(Modifier.width(10.dp))
        Text(
            text = label,
            color = if (selected) BeeYellow else BeeText,
            fontSize = 16.sp,
            fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal
        )
    }
}

@Composable
fun HexagonLogo(modifier: Modifier = Modifier) {
    Canvas(modifier = modifier) {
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
        drawPath(path = path, color = BeeYellow, style = Stroke(width = 3f))
        drawCircle(color = BeeYellow, radius = radius * 0.22f, center = Offset(cx, cy))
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
            .background(BeePanel, RoundedCornerShape(12.dp))
            .border(1.dp, BeeBorder, RoundedCornerShape(12.dp))
            .padding(16.dp)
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
    Button(
        onClick = onClick,
        enabled = enabled,
        colors = ButtonDefaults.buttonColors(
            containerColor = BeeYellow,
            contentColor = Color.Black,
            disabledContainerColor = Color(0xFF3A3200),
            disabledContentColor = BeeMuted
        ),
        shape = RoundedCornerShape(8.dp)
    ) {
        Text(text = text, fontWeight = FontWeight.Bold)
    }
}

@Composable
fun GhostButton(
    text: String,
    enabled: Boolean = true,
    textColor: Color = BeeText,
    onClick: () -> Unit
) {
    OutlinedButton(
        onClick = onClick,
        enabled = enabled,
        shape = RoundedCornerShape(8.dp),
        border = ButtonDefaults.outlinedButtonBorder(enabled = enabled)
    ) {
        Text(text = text, color = if (enabled) textColor else BeeMuted)
    }
}

@Composable
fun ChoiceChip(label: String, selected: Boolean, onClick: () -> Unit) {
    Box(
        modifier = Modifier
            .background(
                if (selected) BeeYellow else BeePanelAlt,
                RoundedCornerShape(8.dp)
            )
            .border(
                1.dp,
                if (selected) BeeYellow else BeeBorder,
                RoundedCornerShape(8.dp)
            )
            .clickable { onClick() }
            .padding(horizontal = 14.dp, vertical = 9.dp)
    ) {
        Text(
            text = label,
            color = if (selected) Color.Black else BeeText,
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
        fontSize = 26.sp,
        fontWeight = FontWeight.Bold
    )
    if (subtitle.isNotBlank()) {
        Spacer(Modifier.height(4.dp))
        Text(text = subtitle, color = BeeMuted, fontSize = 14.sp)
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
