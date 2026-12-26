package io.github.k0s1nski.pecule

import android.Manifest
import android.app.Notification
import android.app.NotificationManager
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.work.ListenableWorker.Result
import androidx.work.testing.TestWorkerBuilder
import java.util.concurrent.Executors
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Shadows.shadowOf

@RunWith(AndroidJUnit4::class)
class AlertsTest {
    private val app = ApplicationProvider.getApplicationContext<TestApp>()
    private val owner = OwnerServer()
    private val manager = app.getSystemService(NotificationManager::class.java)

    @Before
    fun allow() = shadowOf(app).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)

    @After
    fun close() = owner.close()

    private fun attempts(vararg last: String) = last.withIndex().joinToString(",", """{"items":[""", "]}") { (index, at) ->
        """{"id":$index,"address":"203.0.113.$index","kind":"no_certificate","label":"Connexion sans téléphone accepté",
            "zone":"edge","count":3,"first_at":"2026-12-26T10:00:00+00:00","last_at":"$at"}"""
    }

    private fun check() = TestWorkerBuilder.from(app, AlertWorker::class.java, Executors.newSingleThreadExecutor()).build().doWork()

    private fun shown() = shadowOf(manager).allNotifications.map { it.extras.getString(Notification.EXTRA_TEXT) }

    @Test
    fun `new attempts are announced once`() {
        owner.link(app)
        owner.answers["device/alerts"] = attempts("2026-12-26T10:00:00+00:00")
        assertEquals(Result.success(), check())
        assertEquals("nothing old at the pairing", emptyList<String>(), shown())
        owner.answers["device/alerts"] = attempts("2026-12-26T10:00:00+00:00", "2026-12-26T11:00:00.5+00:00")
        check()
        assertEquals(listOf("Connexion sans téléphone accepté : 203.0.113.1"), shown())
        manager.cancelAll()
        check()
        assertEquals(emptyList<String>(), shown())
        // The same line again: its count grew within the hour.
        owner.answers["device/alerts"] = attempts("2026-12-26T12:00:00+00:00", "2026-12-26T12:01:00+00:00")
        check()
        assertEquals(listOf("Connexion sans téléphone accepté : 203.0.113.1, et 1 autre"), shown())
    }

    @Test
    fun `the locked screen does not say from where`() {
        owner.link(app)
        owner.answers["device/alerts"] = attempts()
        check()
        owner.answers["device/alerts"] = attempts("2026-12-26T11:00:00+00:00")
        check()
        val notification = shadowOf(manager).allNotifications.single()
        assertEquals(Notification.VISIBILITY_PRIVATE, notification.visibility)
        assertFalse("203" in notification.publicVersion.extras.getString(Notification.EXTRA_TEXT)!!)
    }

    @Test
    fun `an unlinked phone asks nothing, a closed door is not tried again, no network is`() {
        assertEquals(Result.success(), check())
        assertEquals(0, owner.server.requests.size)
        owner.link(app)
        owner.answers["device/alerts"] = null
        assertEquals(Result.success(), check())
        owner.close()
        assertEquals(Result.retry(), check())
    }
}
