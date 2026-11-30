package org.sayit.seva

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.content.ContentValues
import android.content.pm.PackageManager
import android.os.Bundle
import android.os.Environment
import android.provider.MediaStore
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowManager
import android.webkit.CookieManager
import android.webkit.PermissionRequest
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import java.io.File
import java.security.SecureRandom
import kotlin.concurrent.thread

/**
 * One screen that flips between the operator view and the citizen view. Both are
 * the web pages the desktop app uses, served on this phone only.
 */
class MainActivity : Activity() {
    private lateinit var seva: PyObject
    private lateinit var message: TextView
    private lateinit var bar: ProgressBar
    private lateinit var buttons: LinearLayout
    private var operator: WebView? = null

    /** Told by seva_android.download. */
    inner class Progress {
        fun update(number: Int, count: Int, percent: Int) = runOnUiThread {
            message.text = "Downloading file $number of $count: $percent%\nKeep this screen open."
            bar.progress = percent
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        showSetup()
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), 1)
        }
        work("Starting") {
            seva = Python.getInstance().getModule("seva_android")
            seva.callAttr("configure", filesDir.absolutePath)
            val ready = seva.callAttr("models_ready").toBoolean()
            runOnUiThread { if (ready) offerStart() else offerDownload() }
        }
    }

    private fun showSetup() {
        val pad = (24 * resources.displayMetrics.density).toInt()
        message = TextView(this).apply { textSize = 18f }
        bar = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply { max = 100 }
        buttons = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(pad, pad, pad, pad)
            addView(TextView(context).apply {
                text = "SayIt Seva\nDemo: nothing is sent to any government portal."
                textSize = 22f
                setPadding(0, 0, 0, pad)
            })
            addView(message, MATCH_PARENT, WRAP_CONTENT)
            addView(bar, MATCH_PARENT, WRAP_CONTENT)
            addView(buttons, MATCH_PARENT, WRAP_CONTENT)
        })
    }

    private fun show(text: String, vararg choices: Pair<String, () -> Unit>) {
        message.text = text
        bar.visibility = View.GONE
        buttons.removeAllViews()
        for ((label, action) in choices) {
            buttons.addView(Button(this).apply {
                this.text = label
                setOnClickListener { action() }
            }, MATCH_PARENT, WRAP_CONTENT)
        }
    }

    private fun work(label: String, task: () -> Unit) {
        show("$label…")
        thread {
            try {
                task()
            } catch (error: Exception) {
                runOnUiThread { show("$label failed: ${error.message}", "Close" to { finish() }, "Try again" to { recreate() }) }
            }
        }
    }

    private fun offerDownload() = show(
        "Speech needs about 600 MB of models, downloaded once. Use Wi-Fi. " +
            "After that no internet is needed.\n\nThe voices are Meta MMS-TTS, " +
            "CC-BY-NC 4.0: non-commercial use only.",
        "Download now" to {
            work("Downloading") {
                seva.callAttr("download", Progress())
                runOnUiThread { offerStart() }
            }
            bar.visibility = View.VISIBLE
        },
        "Skip: type every value" to { offerStart() },
    )

    private fun offerStart() = show(
        "Ready.",
        "Start demo" to { open(true) },
        "Start with real entries" to { open(false) },
    )

    private fun open(demo: Boolean) = work("Opening") {
        val key = ByteArray(24).also { SecureRandom().nextBytes(it) }
            .joinToString("") { "%02x".format(it) }
        val port = seva.callAttr("start", key, demo).toInt()
        runOnUiThread { showApp("http://localhost:$port", key) }
    }

    @SuppressLint("SetJavaScriptEnabled", "ClickableViewAccessibility")
    private fun showApp(base: String, key: String) {
        CookieManager.getInstance().setCookie(base, "seva_key=$key; SameSite=Strict")
        fun page(path: String) = WebView(this).apply {
            settings.javaScriptEnabled = true
            // The pages lay themselves out for a phone when they see this.
            settings.userAgentString += " SevaApp"
            settings.mediaPlaybackRequiresUserGesture = false
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            webViewClient = object : WebViewClient() {
                override fun onPageFinished(view: WebView, url: String) {
                    // One phone: the second screen is the button below.
                    view.evaluateJavascript(
                        "document.querySelector('a[href=\"/citizen\"]')?.remove()", null,
                    )
                }
            }
            webChromeClient = object : WebChromeClient() {
                override fun onPermissionRequest(request: PermissionRequest) {
                    val local = request.origin.host == "localhost"
                    val audio = request.resources.contains(PermissionRequest.RESOURCE_AUDIO_CAPTURE)
                    val allowed = checkSelfPermission(Manifest.permission.RECORD_AUDIO) ==
                        PackageManager.PERMISSION_GRANTED
                    if (!allowed) {
                        requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), 1)
                    }
                    if (local && audio && allowed) {
                        request.grant(arrayOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE))
                    } else {
                        request.deny()
                    }
                }
            }
            setDownloadListener { _, _, _, _, _ -> saveReceipt() }
            loadUrl("$base$path")
        }

        val desk = page("/operator").also { operator = it }
        val citizen = page("/citizen")
        val talk = Button(this).apply {
            text = "ಒತ್ತಿ ಹಿಡಿದು ಮಾತನಾಡಿ · Hold to talk"
            textSize = 20f
            visibility = View.GONE
            setOnTouchListener { view, event ->
                when (event.actionMasked) {
                    MotionEvent.ACTION_DOWN -> {
                        view.isPressed = true
                        // The microphone only opens for the page that has focus.
                        desk.requestFocus()
                        desk.evaluateJavascript("press()", null)
                    }
                    MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                        view.isPressed = false
                        desk.evaluateJavascript("release()", null)
                    }
                }
                true
            }
        }
        val flip = Button(this).apply { text = "Show citizen screen" }
        flip.setOnClickListener {
            val toCitizen = talk.visibility != View.VISIBLE
            (if (toCitizen) citizen else desk).bringToFront()
            talk.visibility = if (toCitizen) View.VISIBLE else View.GONE
            flip.text = if (toCitizen) "Back to operator" else "Show citizen screen"
        }

        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            addView(flip, MATCH_PARENT, WRAP_CONTENT)
            addView(FrameLayout(context).apply {
                addView(citizen, MATCH_PARENT, MATCH_PARENT)
                addView(desk, MATCH_PARENT, MATCH_PARENT)
            }, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
            addView(talk, MATCH_PARENT, (88 * resources.displayMetrics.density).toInt())
        })
        desk.requestFocus()
    }

    /** Copy the consented audio receipt into the phone's Downloads folder. */
    private fun saveReceipt() {
        val source = File(seva.callAttr("receipt_path").toString())
        if (!source.isFile) return
        val values = ContentValues().apply {
            put(MediaStore.Downloads.DISPLAY_NAME, source.name)
            put(MediaStore.Downloads.MIME_TYPE, "audio/wav")
            put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS)
        }
        val target = contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values) ?: return
        contentResolver.openOutputStream(target)?.use { out -> source.inputStream().use { it.copyTo(out) } }
        Toast.makeText(this, "Saved to Downloads: ${source.name}", Toast.LENGTH_LONG).show()
    }

    override fun onPause() {
        // The microphone is only ever open while the button is held.
        operator?.evaluateJavascript("cancel()", null)
        super.onPause()
    }
}
