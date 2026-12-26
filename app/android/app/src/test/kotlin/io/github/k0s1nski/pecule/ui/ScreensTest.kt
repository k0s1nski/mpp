package io.github.k0s1nski.pecule.ui

import android.graphics.Bitmap
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.hasScrollToNodeAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToNode
import androidx.test.ext.junit.runners.AndroidJUnit4
import io.github.k0s1nski.pecule.AccountsView
import io.github.k0s1nski.pecule.HomeView
import io.github.k0s1nski.pecule.Load
import io.github.k0s1nski.pecule.MonthView
import io.github.k0s1nski.pecule.R
import io.github.k0s1nski.pecule.Trouble
import io.github.k0s1nski.pecule.link.Account
import io.github.k0s1nski.pecule.link.Attempt
import io.github.k0s1nski.pecule.link.Balance
import io.github.k0s1nski.pecule.link.CategoryLine
import io.github.k0s1nski.pecule.link.Freshness
import io.github.k0s1nski.pecule.link.Group
import io.github.k0s1nski.pecule.link.History
import io.github.k0s1nski.pecule.link.MonthSummary
import io.github.k0s1nski.pecule.link.Movement
import io.github.k0s1nski.pecule.link.Point
import io.github.k0s1nski.pecule.link.Portfolio
import io.github.k0s1nski.pecule.link.Position
import io.github.k0s1nski.pecule.link.Todo
import io.github.k0s1nski.pecule.link.TodoItem
import io.github.k0s1nski.pecule.link.Totals
import java.io.File
import java.math.BigDecimal
import java.time.Instant
import java.time.LocalDate
import java.time.YearMonth
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/** Each screen in light and dark, with invented figures. The pictures go to app/build/screens. */
@RunWith(AndroidJUnit4::class)
class ScreensTest {
    @get:Rule val compose = createComposeRule()

    private fun show(name: String, dark: Boolean = false, content: @Composable () -> Unit) {
        compose.setContent { PeculeTheme(dark) { content() } }
        compose.waitForIdle()
        val folder = File("build/screens").apply { mkdirs() }
        val picture = compose.onNode(isRoot()).captureToImage().asAndroidBitmap()
        File(folder, "$name.png").outputStream().use { picture.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    private fun showTab(tab: Tab, dark: Boolean = false, content: LazyListScope.() -> Unit) =
        show("${tab.name.lowercase()}${if (dark) "-dark" else ""}", dark) {
            OpenScreens({}, tab) { LoadedList(Load(Unit), {}) { content() } }
        }

    private fun see(text: String) {
        compose.onNode(hasScrollToNodeAction()).performScrollToNode(hasText(text, substring = true))
    }

    @Test
    fun `home shows the net worth, the groupings and what to do`() {
        showTab(Tab.HOME) { home(HOME) }
        compose.onNodeWithText("40\u00A0100\u00A0€").assertIsDisplayed()
        compose.onNodeWithText("+890,00\u00A0€ en 90 jours").assertIsDisplayed()
        see("Accès à Banque : 5 jours restants")
    }

    @Test
    fun `home in the dark`() = showTab(Tab.HOME, dark = true) { home(HOME) }

    @Test
    fun `accounts follow the owner's groupings, unknown amounts are said`() {
        showTab(Tab.ACCOUNTS) { accounts(ACCOUNTS) }
        listOf("Liquidités", "Compte courant", "Montant inconnu", "Autres comptes").forEach(::see)
    }

    @Test
    fun `movements by day`() {
        show("movements") { OpenScreens({}, Tab.MOVEMENTS) { Column {
            MonthChoice(YearMonth.of(2026, 12)) {}
            LoadedList(Load(MONTH), {}) { month(it) }
        } } }
        compose.onNodeWithText("Décembre 2026").assertIsDisplayed()
        listOf("Boulangerie", "Employeur", "−12,30\u00A0€").forEach(::see)
    }

    @Test
    fun `placements by value, dark too`() {
        showTab(Tab.PLACEMENTS, dark = true) { placements(PORTFOLIO) }
        listOf("Airbus SE", "10 × 110,00\u00A0€", "Cours attendu").forEach(::see)
    }

    @Test
    fun `security lists the attempts`() {
        showTab(Tab.SECURITY) { security(ATTEMPTS, Instant.parse("2027-12-26T12:00:00Z")) {} }
        listOf("Connexion sans téléphone accepté", "203.0.113.7 · 3 essais", "26 déc. 2027").forEach(::see)
    }

    @Test
    fun `a trouble keeps the last figures and offers to try again`() {
        var again = 0
        show("trouble") {
            OpenScreens({}) { LoadedList(Load(HOME, trouble = Trouble.IMPOSTOR), { again++ }) { home(it) } }
        }
        compose.onNodeWithText("40\u00A0100\u00A0€").assertIsDisplayed()
        compose.onNodeWithText("Réessayer").performClick()
        assertEquals(1, again)
    }

    @Test
    fun `the number to compare is read digit by digit`() {
        show("comparing") { Comparing("042137") }
        compose.onNodeWithText("042\u00A0137").assertIsDisplayed()
        compose.onNodeWithContentDescription("Numéro à comparer : 0 4 2 1 3 7").assertExists()
    }

    @Test
    fun `welcome says what is wrong`() {
        var scans = 0
        show("welcome", dark = true) { Welcome(R.string.link_no_biometrics) { scans++ } }
        compose.onNodeWithText("Scanner le QR code").performClick()
        assertEquals(1, scans)
    }

    @Test
    fun `forgetting asks first`() {
        var forgotten = 0
        show("unlock") { Unlock(busy = true, problem = R.string.trouble_refused, unlock = {}, forget = { forgotten++ }) }
        compose.onNodeWithText("Déverrouiller").assertIsNotEnabled()
        compose.onNodeWithText("Oublier ce serveur").performClick()
        assertEquals(0, forgotten)
        compose.onNodeWithText("Effacer les clés").performClick()
        assertEquals(1, forgotten)
    }

    private companion object {
        fun euros(text: String) = BigDecimal(text)
        val PORTFOLIO = Portfolio(
            positions = listOf(
                Position(1, 1, "AIR.PA", "Airbus SE", euros("10.000000"), euros("100.00"), euros("110.00"), "2026-12-24",
                    euros("1100.00"), false, euros("100.00"), null),
                Position(2, 3, "FCPE", "Fonds d'épargne salariale au nom particulièrement long", euros("40.512300"), euros("50.00"),
                    euros("45.00"), "2026-12-24", euros("1823.05"), true, euros("-202.57"), null),
                Position(1, 4, "NEW.PA", "Newco", euros("3"), euros("20.00"), null, null, null, false, null, "no_price"),
            ),
            totals = Totals(euros("2923.05"), euros("3025.62"), euros("-102.57"), euros("12.00"), true),
            groups = listOf(Group(1, "Liquidités", true, euros("8176.95"), false), Group(2, "Épargne", true, euros("22000.00"), false),
                Group(3, "Bourse", true, euros("2923.05"), true), Group(5, "Retraite", true, euros("7000.00"), false)),
            netWorth = euros("40100.00"), netWorthIncomplete = true,
        )
        val HOME = HomeView(PORTFOLIO,
            History((0..90).map { Point(LocalDate.of(2026, 9, 27).plusDays(it.toLong()).toString(),
                euros("${39210 + it * 11 + (it % 9) * 37 - if (it == 90) 100 else 0}.00"), it < 30) }, false),
            Todo(Freshness("2026-12-24T17:45:00+00:00", false), listOf(
                TodoItem("intrusion", "alert", "3 tentatives d'accès refusées", "Au cours des dernières 24 heures."),
                TodoItem("consent_expiring", "warn", "Accès à Banque : 5 jours restants", "Renouvelez-le pour garder la synchronisation."),
            )))
        val ACCOUNTS = AccountsView(PORTFOLIO,
            listOf(Account(1, "Compte courant", "current", "Banque", 1, null, null), Account(2, "Livret", "savings", "Banque", 2, null, null),
                Account(3, "Compte-titres", "cto", "Courtier", 3, null, null), Account(4, "Ancien compte", "current", "Autre", null, null, null)),
            listOf(Balance(1, euros("8176.95"), "2026-12-24"), Balance(2, euros("22000.00"), null), Balance(3, null, null))
                .associateBy { it.accountId })
        val MONTH = MonthView(YearMonth.of(2026, 12),
            MonthSummary("2026-12", euros("2500.00"), euros("-1312.30"), listOf(CategoryLine(1, "Courses", false, euros("-12.30"), null))),
            listOf(Movement(1, 1, "2026-12-24", euros("-12.30"), "EUR", "CB BOULANGERIE", "Boulangerie", 1),
                Movement(2, 1, "2026-12-24", euros("-1300.00"), "EUR", "Loyer", null, null),
                Movement(3, 1, "2026-12-23", euros("2500.00"), "EUR", "VIR", "Employeur", 2)),
            mapOf(1L to "Compte courant"), mapOf(1L to "Courses", 2L to "Revenus"))
        val ATTEMPTS = listOf(Attempt(1, "203.0.113.7", "no_certificate", "Connexion sans téléphone accepté", 3,
            "2026-12-26T10:00:00+00:00", "2026-12-26T10:05:00+00:00"),
            Attempt(2, "2001:db8::/64", "bad_certificate", "Certificat étranger ou périmé", 1, "2026-12-25T10:00:00+00:00", "2026-12-25T10:00:00+00:00"))
    }
}
