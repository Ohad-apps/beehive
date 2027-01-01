package com.ohadapps.beehive

import android.content.Context
import android.content.SharedPreferences
import org.json.JSONArray
import org.json.JSONObject

/**
 * Non-secret local data: constitution, saved chats, project lessons,
 * appearance and build-notification preferences.
 * Plain SharedPreferences on the tablet only. Secrets stay in SecureStore.
 */

/** Appearance choice. SYSTEM follows the tablet's dark/light setting. */
enum class ThemeMode(val label: String) {
    DARK("Dark"),
    LIGHT("Light"),
    SYSTEM("System")
}

data class SavedChat(
    val id: String,
    val title: String,
    val status: String, // draft | building | live | failed
    val updatedAtMs: Long,
    val messages: List<ChatTurn>,
    val plan: PlanState?,
    val issueNumber: Int = 0,
    val issueUrl: String = "",
    val repoName: String = "",
    val acceptanceCriteria: List<String> = emptyList(),
    val summaryLine: String = "",
    val memory: List<String> = emptyList()
) {
    fun toJson(): JSONObject {
        val msgs = JSONArray()
        for (turn in messages) {
            msgs.put(
                JSONObject()
                    .put("role", turn.role)
                    .put("content", turn.content)
            )
        }
        return JSONObject()
            .put("id", id)
            .put("title", title)
            .put("status", status)
            .put("updated_at", updatedAtMs)
            .put("messages", msgs)
            .put("plan", plan?.toJson() ?: JSONObject.NULL)
            .put("issue_number", issueNumber)
            .put("issue_url", issueUrl)
            .put("repo_name", repoName)
            .put("acceptance_criteria", JSONArray(acceptanceCriteria))
            .put("summary_line", summaryLine)
            .put("memory", JSONArray(memory))
    }

    companion object {
        fun fromJson(obj: JSONObject): SavedChat {
            val msgs = mutableListOf<ChatTurn>()
            val arr = obj.optJSONArray("messages") ?: JSONArray()
            for (i in 0 until arr.length()) {
                val m = arr.optJSONObject(i) ?: continue
                msgs.add(
                    ChatTurn(m.optString("role"), m.optString("content"))
                )
            }
            val planObj = obj.optJSONObject("plan")
            return SavedChat(
                id = obj.optString("id"),
                title = obj.optString("title", "Untitled chat"),
                status = obj.optString("status", "draft"),
                updatedAtMs = obj.optLong("updated_at", 0L),
                messages = msgs,
                plan = planObj?.let { PlanState.fromJson(it) },
                issueNumber = obj.optInt("issue_number", 0),
                issueUrl = obj.optString("issue_url"),
                repoName = obj.optString("repo_name"),
                acceptanceCriteria = obj.stringList("acceptance_criteria"),
                summaryLine = obj.optString("summary_line"),
                memory = obj.stringList("memory")
            )
        }
    }
}

data class ProjectLesson(
    val project: String,
    val lesson: String,
    val createdAtMs: Long
)

class LocalStore(context: Context) {

    private val prefs: SharedPreferences =
        context.applicationContext.getSharedPreferences(
            "beehive_local", Context.MODE_PRIVATE
        )

    // ---------------------------------------------------------- constitution

    fun getConstitution(): String =
        prefs.getString(KEY_CONSTITUTION, null) ?: DEFAULT_CONSTITUTION

    fun setConstitution(value: String) {
        prefs.edit().putString(KEY_CONSTITUTION, value.trim()).apply()
    }

    // ---------------------------------------------------------------- chats

    fun listChats(): List<SavedChat> {
        val raw = prefs.getString(KEY_CHATS, null) ?: return emptyList()
        return try {
            val arr = JSONArray(raw)
            val out = mutableListOf<SavedChat>()
            for (i in 0 until arr.length()) {
                arr.optJSONObject(i)?.let { out.add(SavedChat.fromJson(it)) }
            }
            out.sortedByDescending { it.updatedAtMs }
        } catch (ignored: Exception) {
            emptyList()
        }
    }

    fun saveChat(chat: SavedChat) {
        if (chat.messages.isEmpty()) return
        val chats = listChats().filter { it.id != chat.id }.toMutableList()
        chats.add(0, chat)
        val arr = JSONArray()
        for (item in chats.take(30)) arr.put(item.toJson())
        prefs.edit().putString(KEY_CHATS, arr.toString()).apply()
    }

    fun deleteChat(id: String) {
        val arr = JSONArray()
        for (item in listChats().filter { it.id != id }) arr.put(item.toJson())
        prefs.edit().putString(KEY_CHATS, arr.toString()).apply()
    }

    // -------------------------------------------------------------- lessons

    fun listLessons(): List<ProjectLesson> {
        val raw = prefs.getString(KEY_LESSONS, null) ?: return emptyList()
        return try {
            val arr = JSONArray(raw)
            val out = mutableListOf<ProjectLesson>()
            for (i in 0 until arr.length()) {
                val obj = arr.optJSONObject(i) ?: continue
                out.add(
                    ProjectLesson(
                        project = obj.optString("project"),
                        lesson = obj.optString("lesson"),
                        createdAtMs = obj.optLong("created_at", 0L)
                    )
                )
            }
            out
        } catch (ignored: Exception) {
            emptyList()
        }
    }

    fun addLesson(project: String, lesson: String) {
        val clean = lesson.trim()
        if (clean.isBlank()) return
        val lessons = listLessons().toMutableList()
        // One distilled line per project: replace the older line.
        lessons.removeAll { it.project.equals(project, ignoreCase = true) }
        lessons.add(
            0,
            ProjectLesson(project, clean, System.currentTimeMillis())
        )
        writeLessons(lessons.take(30))
    }

    fun updateLesson(project: String, lesson: String) = addLesson(project, lesson)

    fun deleteLesson(project: String) {
        writeLessons(
            listLessons().filter {
                !it.project.equals(project, ignoreCase = true)
            }
        )
    }

    private fun writeLessons(lessons: List<ProjectLesson>) {
        val arr = JSONArray()
        for (item in lessons) {
            arr.put(
                JSONObject()
                    .put("project", item.project)
                    .put("lesson", item.lesson)
                    .put("created_at", item.createdAtMs)
            )
        }
        prefs.edit().putString(KEY_LESSONS, arr.toString()).apply()
    }

    // ------------------------------------------------------------ appearance

    fun getThemeMode(): ThemeMode =
        try {
            // Dark-first: black/yellow is the hive's home look.
            // Light and System remain one tap away in Settings.
            ThemeMode.valueOf(
                prefs.getString(KEY_THEME_MODE, ThemeMode.DARK.name)
                    ?: ThemeMode.DARK.name
            )
        } catch (ignored: Exception) {
            ThemeMode.DARK
        }

    fun setThemeMode(mode: ThemeMode) {
        prefs.edit().putString(KEY_THEME_MODE, mode.name).apply()
    }

    // ------------------------------------------------- build notifications

    fun notificationsEnabled(): Boolean =
        prefs.getBoolean(KEY_NOTIFY_ENABLED, true)

    fun setNotificationsEnabled(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_NOTIFY_ENABLED, enabled).apply()
    }

    /** Run id being watched for a finish notification; 0 = not known yet. */
    fun watchedRunId(): Long = prefs.getLong(KEY_WATCH_RUN_ID, 0L)

    fun watchStartedAtMs(): Long = prefs.getLong(KEY_WATCH_STARTED_MS, 0L)

    fun watchTitle(): String = prefs.getString(KEY_WATCH_TITLE, "") ?: ""

    fun setWatch(runId: Long, startedAtMs: Long, title: String) {
        prefs.edit()
            .putLong(KEY_WATCH_RUN_ID, runId)
            .putLong(KEY_WATCH_STARTED_MS, startedAtMs)
            .putString(KEY_WATCH_TITLE, title)
            .apply()
    }

    fun clearWatch() {
        prefs.edit()
            .remove(KEY_WATCH_RUN_ID)
            .remove(KEY_WATCH_STARTED_MS)
            .remove(KEY_WATCH_TITLE)
            .apply()
    }

    companion object {
        private const val KEY_CONSTITUTION = "constitution"
        private const val KEY_CHATS = "saved_chats"
        private const val KEY_LESSONS = "project_lessons"
        private const val KEY_THEME_MODE = "theme_mode"
        private const val KEY_NOTIFY_ENABLED = "notify_enabled"
        private const val KEY_WATCH_RUN_ID = "watch_run_id"
        private const val KEY_WATCH_STARTED_MS = "watch_started_ms"
        private const val KEY_WATCH_TITLE = "watch_title"
    }
}
