package com.ohadapps.beehive

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

/**
 * Build-finished notifications.
 *
 * When a build is sent (or an active run is seen on the Live page), the
 * app records a "watch" in LocalStore and schedules a one-off
 * JobScheduler job that re-schedules itself roughly every 90 seconds
 * until the watched workflow run completes, then posts a notification
 * that opens the Live page.
 *
 * Honest limits: this is polling, not push. Android may defer jobs in
 * Doze or battery saver, so the notification can arrive minutes late.
 * Watching stops after 3 hours, needs the GitHub token saved in
 * Settings, and force-stopping the app cancels the job until the app
 * is opened again. No new dependency: JobScheduler is a platform API
 * (WorkManager is not in this app's dependency list).
 */
object BuildNotifications {

    private const val JOB_ID = 4201
    private const val CHANNEL_ID = "builds"
    private const val CHECK_DELAY_MS = 90_000L
    private const val RETRY_DELAY_MS = 180_000L
    private const val MAX_WATCH_MS = 3L * 60 * 60 * 1000

    fun hasPermission(context: Context): Boolean {
        if (Build.VERSION.SDK_INT < 33) return true
        return ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.POST_NOTIFICATIONS
        ) == PackageManager.PERMISSION_GRANTED
    }

    /**
     * Start watching a build. [runId] 0 means the run does not exist
     * yet (issue just sent); the watcher then adopts the next factory
     * run created after now.
     */
    fun watch(context: Context, runId: Long, title: String) {
        val local = LocalStore(context)
        if (!local.notificationsEnabled()) return
        val existingId = local.watchedRunId()
        val started = local.watchStartedAtMs()
        // Keep the original start time when the same watch is refreshed
        // (Live page sees the run, then adopts its id).
        val keepStart = started > 0 &&
            (existingId == runId || existingId == 0L || runId == 0L)
        local.setWatch(
            runId = if (runId != 0L) runId else existingId,
            startedAtMs = if (keepStart) started else System.currentTimeMillis(),
            title = title.ifBlank { local.watchTitle() }
        )
        schedule(context, CHECK_DELAY_MS)
    }

    fun cancelWatch(context: Context) {
        LocalStore(context).clearWatch()
        val scheduler =
            context.getSystemService(Context.JOB_SCHEDULER_SERVICE)
                as? JobScheduler
        scheduler?.cancel(JOB_ID)
    }

    /** Re-arm the job on app start if a watch was left pending. */
    fun resumeIfWatching(context: Context) {
        val local = LocalStore(context)
        if (!local.notificationsEnabled()) return
        if (local.watchStartedAtMs() <= 0) return
        schedule(context, 30_000L)
    }

    internal fun schedule(context: Context, delayMs: Long) {
        val scheduler =
            context.getSystemService(Context.JOB_SCHEDULER_SERVICE)
                as? JobScheduler ?: return
        val info = JobInfo.Builder(
            JOB_ID,
            ComponentName(context, BuildWatchJobService::class.java)
        )
            .setMinimumLatency(delayMs)
            .setOverrideDeadline(delayMs + 180_000L)
            .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
            .setPersisted(true)
            .build()
        try {
            scheduler.schedule(info)
        } catch (ignored: Exception) {
            // Scheduling can fail if the app is force-stopped or the
            // boot permission is missing; the Live page still shows
            // the result in-app, so this stays a soft failure.
        }
    }

    /** Post the finished notification (also used by the Live page). */
    fun notifyFinished(context: Context, run: WorkflowRun, title: String) {
        if (!LocalStore(context).notificationsEnabled()) return
        if (!hasPermission(context)) return
        val manager = NotificationManagerCompat.from(context)
        if (!manager.areNotificationsEnabled()) return
        ensureChannel(context)
        val conclusion = run.conclusion.ifBlank { "completed" }
        val headline = when {
            conclusion.contains("success", ignoreCase = true) ->
                "Build finished"
            conclusion.contains("cancel", ignoreCase = true) ->
                "Build cancelled"
            else -> "Build failed"
        }
        val detail = title.ifBlank { run.name.ifBlank { "beehive build" } }
        val text = "$detail - $conclusion. Tap to open Live."
        val intent = Intent(context, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or
                Intent.FLAG_ACTIVITY_CLEAR_TOP
            putExtra(MainActivity.EXTRA_OPEN_PAGE, "live")
        }
        val pending = PendingIntent.getActivity(
            context,
            4202,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or
                PendingIntent.FLAG_IMMUTABLE
        )
        val notification = NotificationCompat.Builder(context, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_bee)
            .setContentTitle(headline)
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setPriority(NotificationCompat.PRIORITY_DEFAULT)
            .setAutoCancel(true)
            .setContentIntent(pending)
            .build()
        try {
            // One notification per run; the in-app and job paths share
            // this id, so a duplicate replaces instead of stacking.
            manager.notify((run.id % 100_000).toInt() + 5000, notification)
        } catch (ignored: SecurityException) {
            // Permission revoked between check and post; stay silent.
        }
    }

    private fun ensureChannel(context: Context) {
        if (Build.VERSION.SDK_INT < 26) return
        val manager =
            context.getSystemService(Context.NOTIFICATION_SERVICE)
                as? NotificationManager ?: return
        if (manager.getNotificationChannel(CHANNEL_ID) != null) return
        manager.createNotificationChannel(
            NotificationChannel(
                CHANNEL_ID,
                "Build results",
                NotificationManager.IMPORTANCE_DEFAULT
            ).apply {
                description = "Notifies when a beehive build finishes."
            }
        )
    }

    /**
     * One watcher tick. Returns the delay before the next tick, or -1
     * when the watch is over. The job service schedules the next tick
     * only after finishing this job, so a job never replaces itself
     * while running. Runs on a background dispatcher.
     */
    internal suspend fun checkOnce(context: Context): Long {
        val local = LocalStore(context)
        if (!local.notificationsEnabled()) {
            local.clearWatch()
            return -1L
        }
        val started = local.watchStartedAtMs()
        if (started <= 0) return -1L
        if (System.currentTimeMillis() - started > MAX_WATCH_MS) {
            local.clearWatch()
            return -1L
        }
        val token = try {
            SecureStore(context).getGithubToken()
        } catch (e: Exception) {
            ""
        }
        if (token.isBlank()) {
            return RETRY_DELAY_MS
        }
        val watchedId = local.watchedRunId()
        val run = try {
            if (watchedId > 0) {
                Api.runById(token, watchedId)
            } else {
                Api.latestRun(token)
            }
        } catch (e: Exception) {
            return RETRY_DELAY_MS
        }
        if (run == null) {
            // Run not created yet, or gone. Keep waiting until the cap,
            // unless we had a concrete id that vanished for good.
            if (watchedId > 0) {
                local.clearWatch()
                return -1L
            }
            return CHECK_DELAY_MS
        }
        if (watchedId == 0L) {
            // Adopt only a factory run created around/after the issue
            // was sent, so an unrelated app-APK build is not reported
            // as the build result.
            val createdMs = parseIsoToMillis(run.createdAt) ?: 0L
            val isFactory = run.name.contains("factory", ignoreCase = true)
            if (!isFactory || createdMs < started - 10 * 60_000L) {
                return CHECK_DELAY_MS
            }
            local.setWatch(run.id, started, local.watchTitle())
        }
        if (run.status == "completed") {
            val title = local.watchTitle()
            local.clearWatch()
            notifyFinished(context, run, title)
            return -1L
        }
        return CHECK_DELAY_MS
    }
}

class BuildWatchJobService : JobService() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    override fun onStartJob(params: JobParameters?): Boolean {
        scope.launch {
            var nextDelay = -1L
            try {
                nextDelay =
                    BuildNotifications.checkOnce(applicationContext)
            } catch (ignored: Exception) {
                // A failed tick retries; the 3h cap still ends it.
                nextDelay = 180_000L
            } finally {
                jobFinished(params, false)
                if (nextDelay > 0) {
                    BuildNotifications.schedule(
                        applicationContext,
                        nextDelay
                    )
                }
            }
        }
        return true
    }

    override fun onStopJob(params: JobParameters?): Boolean {
        // Let Android reschedule if it stopped us early (Doze etc.).
        return true
    }
}
