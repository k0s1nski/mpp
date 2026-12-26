package io.github.k0s1nski.pecule

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.content.ContextCompat
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequest
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import io.github.k0s1nski.pecule.link.Attempt
import io.github.k0s1nski.pecule.link.LinkException
import java.time.Instant
import java.time.OffsetDateTime
import java.util.concurrent.TimeUnit

/** Asks the server every 15 minutes, directly: no Google service learns that somebody tried to get in. */
class AlertWorker(context: Context, parameters: WorkerParameters) : Worker(context, parameters) {
    override fun doWork(): Result {
        val app = applicationContext as PeculeApp
        if (!app.phone.linked) return Result.success()
        return try {
            app.phone.renewIfNeeded(Instant.now())
            val fresh = freshAttempts(app.phone.server().alerts(), app.store)
            if (fresh.isNotEmpty()) announce(app, fresh)
            Result.success()
        } catch (error: LinkException) {
            // Without network the next run is soon enough; a closed door would only count as one more attempt.
            if (error is LinkException.Unreachable) Result.retry() else Result.success()
        }
    }

    companion object {
        private const val NAME = "alerts"
        private const val CHANNEL = "attempts"
        private const val EVERY_MINUTES = 15L
        private val LONG_AGO = OffsetDateTime.parse("2000-01-01T00:00:00Z")

        fun schedule(context: Context) {
            val request = PeriodicWorkRequest.Builder(AlertWorker::class.java, EVERY_MINUTES, TimeUnit.MINUTES)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 1, TimeUnit.MINUTES)
                .build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(NAME, ExistingPeriodicWorkPolicy.KEEP, request)
        }

        fun stop(context: Context) {
            WorkManager.getInstance(context).cancelUniqueWork(NAME)
        }

        /** The attempts seen since the last check. The first one, at the pairing, announces nothing old. */
        fun freshAttempts(attempts: List<Attempt>, store: LinkStore): List<Attempt> {
            val known = store.announcedUntil?.let(OffsetDateTime::parse)
            val latest = attempts.maxOfOrNull { OffsetDateTime.parse(it.lastAt) }
            store.announcedUntil = (listOfNotNull(known, latest).maxOrNull() ?: LONG_AGO).toString()
            return if (known == null) emptyList() else attempts.filter { OffsetDateTime.parse(it.lastAt) > known }
        }

        /** Android 12 has no permission to ask: notifications are on until the owner turns them off. */
        fun allowed(context: Context): Boolean =
            (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
                ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) ==
                PackageManager.PERMISSION_GRANTED) &&
                context.getSystemService(NotificationManager::class.java).areNotificationsEnabled()

        private fun announce(context: Context, attempts: List<Attempt>) {
            val manager = context.getSystemService(NotificationManager::class.java)
            manager.createNotificationChannel(NotificationChannel(CHANNEL, context.getString(R.string.channel_attempts),
                NotificationManager.IMPORTANCE_HIGH).apply {
                description = context.getString(R.string.channel_attempts_text)
            })
            if (!allowed(context)) return
            val last = attempts.maxBy { OffsetDateTime.parse(it.lastAt) }
            val text = if (attempts.size == 1) context.getString(R.string.notification_text, last.label, last.address)
            else context.resources.getQuantityString(R.plurals.notification_more, attempts.size - 1,
                last.label, last.address, attempts.size - 1)
            val open = PendingIntent.getActivity(context, 0, Intent(context, MainActivity::class.java),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
            fun base() = Notification.Builder(context, CHANNEL).setSmallIcon(R.drawable.ic_shield)
                .setContentTitle(context.getString(R.string.notification_title))
            // On the locked screen: that something happened, not from where.
            val hidden = base().setContentText(context.getString(R.string.notification_hidden)).build()
            manager.notify(1, base().setContentText(text).setStyle(Notification.BigTextStyle().bigText(text))
                .setContentIntent(open).setAutoCancel(true).setVisibility(Notification.VISIBILITY_PRIVATE)
                .setPublicVersion(hidden).build())
        }
    }
}
