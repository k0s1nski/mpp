package io.github.k0s1nski.pecule.ui

import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.k0s1nski.pecule.Biometrics
import io.github.k0s1nski.pecule.OwnerData
import io.github.k0s1nski.pecule.PeculeApp
import io.github.k0s1nski.pecule.R
import io.github.k0s1nski.pecule.Stage

enum class Tab(@param:StringRes val title: Int, @param:DrawableRes val icon: Int) {
    HOME(R.string.nav_home, R.drawable.ic_home),
    ACCOUNTS(R.string.nav_accounts, R.drawable.ic_accounts),
    MOVEMENTS(R.string.nav_movements, R.drawable.ic_movements),
    PLACEMENTS(R.string.nav_placements, R.drawable.ic_placements),
    SECURITY(R.string.nav_security, R.drawable.ic_shield),
}

@Composable
fun PeculeScreens(app: PeculeApp, biometrics: (String) -> Biometrics) {
    val stage by app.session.stage.collectAsStateWithLifecycle()
    when (val now = stage) {
        Stage.Unlinked -> LinkScreen(app.phone, biometrics, app::linked)
        Stage.Locked -> UnlockScreen(app.phone, biometrics, app.session::opened, app::forget)
        is Stage.Open -> OpenScreens(app::lockNow) { tab -> TabContent(tab, now.data, app) }
    }
}

private fun PeculeApp.lockNow() = session.lock()

@Composable
private fun TabContent(tab: Tab, data: OwnerData, app: PeculeApp) = when (tab) {
    Tab.HOME -> HomeScreen(data.home)
    Tab.ACCOUNTS -> AccountsScreen(data.accounts)
    Tab.MOVEMENTS -> MovementsScreen(data::month)
    Tab.PLACEMENTS -> PlacementsScreen(data.placements)
    Tab.SECURITY -> SecurityScreen(app.phone, app::forget)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun OpenScreens(lock: () -> Unit, first: Tab = Tab.HOME, content: @Composable (Tab) -> Unit) {
    var tab by rememberSaveable { mutableStateOf(first) }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            TopAppBar(
                title = { Text(stringResource(if (tab == Tab.HOME) R.string.app_name else tab.title), style = MaterialTheme.typography.headlineMedium) },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background),
                actions = {
                    IconButton(lock) { Icon(painterResource(R.drawable.ic_lock), stringResource(R.string.lock)) }
                },
            )
        },
        bottomBar = {
            NavigationBar(containerColor = MaterialTheme.colorScheme.surface) {
                Tab.entries.forEach { item ->
                    NavigationBarItem(
                        selected = item == tab, onClick = { tab = item },
                        icon = { Icon(painterResource(item.icon), null) },
                        label = { Text(stringResource(item.title), maxLines = 1, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.labelSmall) },
                        colors = NavigationBarItemDefaults.colors(selectedTextColor = MaterialTheme.colorScheme.onSurface),
                    )
                }
            }
        },
    ) { room -> Box(Modifier.fillMaxSize().padding(room)) { content(tab) } }
}
