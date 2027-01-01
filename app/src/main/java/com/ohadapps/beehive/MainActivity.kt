package com.ohadapps.beehive

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent

class MainActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val store = SecureStore(this)
        val local = LocalStore(this)
        // Emulator screenshots seed a demo chat via: --ez demo true
        val demo = intent?.getBooleanExtra("demo", false) ?: false
        setContent {
            BeehiveTheme {
                BeehiveApp(store, local, demo)
            }
        }
    }
}
