package com.ohadapps.beehive

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue

class MainActivity : ComponentActivity() {

    // Navigation requests from notification taps and app shortcuts.
    // Signals only ever increase, so BeehiveApp can tell a fresh
    // request apart from recomposition.
    private var requestedPage by mutableStateOf<Page?>(null)
    private var requestSignal by mutableIntStateOf(0)
    private var newChatSignal by mutableIntStateOf(0)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val store = SecureStore(this)
        val local = LocalStore(this)
        // Emulator screenshots seed a demo chat via: --ez demo true
        val demo = intent?.getBooleanExtra("demo", false) ?: false
        val demoPanel = intent?.getStringExtra("demo_panel")
        handleNavigationIntent(intent)
        // If a build watch was pending (app killed, reboot), re-arm it.
        BuildNotifications.resumeIfWatching(this)
        setContent {
            BeehiveApp(
                store = store,
                local = local,
                demo = demo,
                demoPanel = demoPanel,
                requestedPage = requestedPage,
                requestSignal = requestSignal,
                newChatSignal = newChatSignal
            )
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleNavigationIntent(intent)
    }

    private fun handleNavigationIntent(intent: Intent?) {
        if (intent == null) return
        val page = when (intent.getStringExtra(EXTRA_OPEN_PAGE)) {
            "chat" -> Page.Chat
            "live" -> Page.Live
            "projects" -> Page.Projects
            "settings" -> Page.Settings
            else -> null
        }
        if (page != null) {
            requestedPage = page
            requestSignal++
        }
        // Shortcut extras arrive as strings; accept both forms.
        val newChat = intent.getBooleanExtra(EXTRA_NEW_CHAT, false) ||
            intent.getStringExtra(EXTRA_NEW_CHAT) == "true"
        if (newChat) {
            requestedPage = Page.Chat
            requestSignal++
            newChatSignal++
        }
    }

    companion object {
        const val EXTRA_OPEN_PAGE = "open_page"
        const val EXTRA_NEW_CHAT = "new_chat"
    }
}
