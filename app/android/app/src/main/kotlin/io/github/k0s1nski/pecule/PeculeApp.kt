package io.github.k0s1nski.pecule

import android.app.Application
import android.net.ConnectivityManager
import android.net.Network
import android.os.SystemClock
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.MainScope

open class PeculeApp : Application() {
    val store by lazy { LinkStore(this) }
    val phone by lazy { Phone(keys(), store, Dispatchers.IO) }
    val session by lazy { Session(phone, MainScope(), Dispatchers.IO, SystemClock::elapsedRealtime) }

    // Emulators keep keys in software: only a debug build accepts that.
    protected open fun keys(): Keys = HardwareKeys(allowSoftware = BuildConfig.DEBUG)

    override fun onCreate() {
        super.onCreate()
        getSystemService(ConnectivityManager::class.java)
            .registerDefaultNetworkCallback(object : ConnectivityManager.NetworkCallback() {
                override fun onAvailable(network: Network) = phone.networkMayHaveChanged()
            })
        if (phone.linked) AlertWorker.schedule(this)
    }

    fun linked() {
        session.linked()
        AlertWorker.schedule(this)
    }

    fun forget() {
        AlertWorker.stop(this)
        session.forget()
    }
}
