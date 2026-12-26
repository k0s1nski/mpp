package io.github.k0s1nski.pecule.ui

import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.view.LifecycleCameraController
import androidx.camera.view.PreviewView
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.NotFoundException
import com.google.zxing.MultiFormatReader
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.common.HybridBinarizer
import io.github.k0s1nski.pecule.R
import io.github.k0s1nski.pecule.link.PairingOffer
import java.util.concurrent.Executors

/** Reads QR codes from camera frames, on the phone: no picture is kept or sent. */
class QrReader(private val found: (String) -> Unit) : ImageAnalysis.Analyzer {
    private val reader = MultiFormatReader().apply {
        setHints(mapOf(DecodeHintType.POSSIBLE_FORMATS to listOf(BarcodeFormat.QR_CODE)))
    }

    override fun analyze(image: ImageProxy) = image.use {
        val plane = image.planes[0]
        val bytes = ByteArray(plane.buffer.remaining()).also { plane.buffer.get(it) }
        // The last row may come without its padding.
        val height = minOf(image.height, bytes.size / plane.rowStride)
        read(bytes, plane.rowStride, image.width, height)?.let(found)
        Unit
    }

    fun read(luminance: ByteArray, stride: Int, width: Int, height: Int): String? = try {
        val source = PlanarYUVLuminanceSource(luminance, stride, height, 0, 0, width, height, false)
        reader.decodeWithState(BinaryBitmap(HybridBinarizer(source))).text
    } catch (_: NotFoundException) {
        null
    } finally {
        reader.reset()
    }
}

@Composable
fun Scanner(cancel: () -> Unit, found: (PairingOffer) -> Unit) {
    val context = LocalContext.current
    var allowed by remember {
        mutableStateOf(ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED)
    }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { allowed = it }
    BackHandler(onBack = cancel)
    LaunchedEffect(Unit) { if (!allowed) ask.launch(Manifest.permission.CAMERA) }
    Entry(stringResource(R.string.link_scan)) {
        if (allowed) Camera(found) else {
            Text(stringResource(R.string.link_camera), textAlign = TextAlign.Center)
            Button({ ask.launch(Manifest.permission.CAMERA) }) { Text(stringResource(R.string.retry)) }
        }
        TextButton(cancel) { Text(stringResource(R.string.cancel)) }
    }
}

@Composable
private fun Camera(found: (PairingOffer) -> Unit) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    var wrong by remember { mutableStateOf(false) }
    val executor = remember { Executors.newSingleThreadExecutor() }
    val controller = remember {
        var done = false
        LifecycleCameraController(context).apply {
            cameraSelector = CameraSelector.DEFAULT_BACK_CAMERA
            setEnabledUseCases(LifecycleCameraController.IMAGE_ANALYSIS)
            setImageAnalysisAnalyzer(executor, QrReader { text ->
                val offer = PairingOffer.parse(text)
                context.mainExecutor.execute {
                    if (offer == null) wrong = true else if (!done) {
                        done = true
                        found(offer)
                    }
                }
            })
        }
    }
    DisposableEffect(owner) {
        controller.bindToLifecycle(owner)
        onDispose {
            controller.unbind()
            executor.shutdown()
        }
    }
    Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(12.dp)) {
        AndroidView({ PreviewView(it).apply { this.controller = controller } },
            Modifier.fillMaxWidth().aspectRatio(1f).clip(MaterialTheme.shapes.large))
        Muted(stringResource(if (wrong) R.string.link_wrong_qr else R.string.link_scan_help), align = TextAlign.Center)
    }
}
