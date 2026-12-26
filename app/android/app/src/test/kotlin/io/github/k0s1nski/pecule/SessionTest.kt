package io.github.k0s1nski.pecule

import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runCurrent
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

@OptIn(ExperimentalCoroutinesApi::class)
@RunWith(AndroidJUnit4::class)
class SessionTest {
    private val app = ApplicationProvider.getApplicationContext<TestApp>()
    private val owner = OwnerServer("device/challenge" to """{"challenge":"abc","device_id":7}""",
        "device/unlock" to """{"access_token":"token","expires_in":900}""", "device/lock" to "")
    private val scope = TestScope()
    private var now = 0L
    private lateinit var session: Session

    @Before
    fun open() {
        owner.link(app)
        val io = StandardTestDispatcher(scope.testScheduler)
        session = Session(app.phone, scope.backgroundScope, io) { now }
        assertEquals(Stage.Locked, session.stage.value)
        session.opened(runBlocking { app.phone.unlock { it } }!!)
    }

    @After
    fun close() = owner.close()

    private fun data() = (session.stage.value as Stage.Open).data

    @Test
    fun `two minutes away lock the app and end the access`() {
        session.left()
        scope.advanceTimeBy(119_000)
        assertTrue(session.stage.value is Stage.Open)
        scope.advanceTimeBy(2_000)
        scope.runCurrent()
        assertEquals(Stage.Locked, session.stage.value)
        assertEquals(1, owner.asked("device/lock"))
    }

    @Test
    fun `a short absence does not lock, a long sleep does even if the timer slept too`() {
        session.left()
        now = 60_000
        session.returned()
        scope.advanceTimeBy(500_000)
        assertTrue(session.stage.value is Stage.Open)
        session.left()
        now += 120_000
        session.returned()
        assertEquals(Stage.Locked, session.stage.value)
    }

    @Test
    fun `the end of the access locks`() {
        owner.answers["portfolio"] = null
        val placements = data().placements
        placements.start()
        scope.runCurrent()
        assertEquals(Trouble.REFUSED, placements.load.value.trouble)
        assertNull(placements.load.value.value)
        assertTrue(session.stage.value is Stage.Open)
        owner.expired = true
        placements.refresh()
        scope.runCurrent()
        assertEquals(Stage.Locked, session.stage.value)
    }

    @Test
    fun `forgetting erases the link even when the server does not answer`() {
        owner.close()
        session.forget()
        scope.runCurrent()
        assertEquals(Stage.Unlinked, session.stage.value)
        assertNull(app.store.read())
    }
}
