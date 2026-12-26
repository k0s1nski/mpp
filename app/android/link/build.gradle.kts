import org.jetbrains.kotlin.gradle.dsl.JvmTarget

// The link with the server, without Android: tested on a plain JVM, also against the real gateway.
plugins {
    `java-test-fixtures`
    alias(libs.plugins.kotlin.jvm)
    alias(libs.plugins.kotlin.serialization)
    alias(libs.plugins.kover)
}

java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}

kotlin {
    compilerOptions {
        jvmTarget = JvmTarget.JVM_17
        allWarningsAsErrors = true
    }
}

dependencies {
    api(libs.serialization.json)
    implementation(libs.okhttp)
    testImplementation(libs.junit)
    testFixturesImplementation(libs.bouncycastle)
    testImplementation(libs.bouncycastle)
}

tasks.test {
    // Set by app/backend/tests/android_harness.py for the test against the real gateway.
    inputs.property("harness", System.getenv("PECULE_HARNESS") ?: "")
}
