package io.github.k0s1nski.pecule.link

import java.io.IOException

/** Why the server gave no usable answer. */
sealed class LinkException(message: String, cause: Throwable? = null) : IOException(message, cause) {
    /** No address answers: no network, server stopped, or outside without the outside address. */
    class Unreachable(cause: Throwable?) : LinkException("The server cannot be reached.", cause)

    /** Something answers in place of the cluster. Nothing was sent to it. */
    class Impostor(cause: Throwable?) : LinkException("Another server answers.", cause)

    /** The right server closed the door: this phone is no longer accepted, or its pairing is over. */
    class Refused(cause: Throwable?) : LinkException("The server closed the connection.", cause)

    /** The 15 minutes of access are over: the owner must unlock again. */
    class Locked : LinkException("The access has ended.")

    /** An answer with an error code of the API. */
    class Answer(val status: Int, val code: String?, val text: String?, cause: Throwable? = null) :
        LinkException("The server answered $status.", cause)
}
