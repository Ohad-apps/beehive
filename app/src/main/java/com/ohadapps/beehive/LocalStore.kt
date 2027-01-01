package com.ohadapps.beehive

import android.content.Context
import android.content.SharedPreferences
import org.json.JSONArray
import org.json.JSONObject

/**
 * Non-secret local data: constitution, saved chats, project lessons.
 * Plain SharedPreferences on the tablet only. Secrets stay in SecureStore.
 */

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
    val summaryLine: String = ""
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
                summaryLine = obj.optString("summary_line")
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

    companion object {
        private const val KEY_CONSTITUTION = "constitution"
        private const val KEY_CHATS = "saved_chats"
        private const val KEY_LESSONS = "project_lessons"
    }
}
