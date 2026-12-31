package com.ohadapps.beehive

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey

/**
 * On-device encrypted storage for the NVIDIA API key and the GitHub token.
 * Backed by EncryptedSharedPreferences with an Android Keystore master key.
 * Keys are never logged and never leave the device except as Authorization
 * headers to NVIDIA / GitHub.
 */
class SecureStore(context: Context) {

    private val appContext: Context = context.applicationContext

    private val prefs: SharedPreferences by lazy {
        val masterKey = MasterKey.Builder(appContext)
            .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
            .build()
        EncryptedSharedPreferences.create(
            appContext,
            FILE_NAME,
            masterKey,
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
        )
    }

    fun getNvidiaKey(): String = prefs.getString(KEY_NVIDIA, "") ?: ""

    fun setNvidiaKey(value: String) {
        prefs.edit().putString(KEY_NVIDIA, value.trim()).apply()
    }

    fun deleteNvidiaKey() {
        prefs.edit().remove(KEY_NVIDIA).apply()
    }

    fun getGithubToken(): String = prefs.getString(KEY_GITHUB, "") ?: ""

    fun setGithubToken(value: String) {
        prefs.edit().putString(KEY_GITHUB, value.trim()).apply()
    }

    fun deleteGithubToken() {
        prefs.edit().remove(KEY_GITHUB).apply()
    }

    companion object {
        private const val FILE_NAME = "beehive_secrets"
        private const val KEY_NVIDIA = "nvidia_api_key"
        private const val KEY_GITHUB = "github_token"
    }
}
