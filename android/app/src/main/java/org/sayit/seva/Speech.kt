package org.sayit.seva

import com.k2fsa.sherpa.onnx.FeatureConfig
import com.k2fsa.sherpa.onnx.OfflineModelConfig
import com.k2fsa.sherpa.onnx.OfflineNemoEncDecCtcModelConfig
import com.k2fsa.sherpa.onnx.OfflineRecognizer
import com.k2fsa.sherpa.onnx.OfflineRecognizerConfig
import com.k2fsa.sherpa.onnx.OfflineTts
import com.k2fsa.sherpa.onnx.OfflineTtsConfig
import com.k2fsa.sherpa.onnx.OfflineTtsModelConfig
import com.k2fsa.sherpa.onnx.OfflineTtsVitsModelConfig
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Offline recognition and speech output. Called from seva_android.py. */
object Speech {
    class Audio(val pcm: ByteArray, val rate: Int)

    private val recognisers = HashMap<String, OfflineRecognizer>()
    private val voices = HashMap<String, OfflineTts>()

    /** [pcm] is 16 kHz mono float32, little-endian. */
    @JvmStatic
    @Synchronized
    fun recognise(folder: String, pcm: ByteArray): String {
        val recogniser = recognisers.getOrPut(folder) {
            OfflineRecognizer(
                assetManager = null,
                config = OfflineRecognizerConfig(
                    featConfig = FeatureConfig(sampleRate = 16000, featureDim = 80),
                    modelConfig = OfflineModelConfig(
                        nemo = OfflineNemoEncDecCtcModelConfig("$folder/model.int8.onnx"),
                        tokens = "$folder/tokens.txt",
                        numThreads = 4,
                    ),
                ),
            )
        }
        val samples = FloatArray(pcm.size / 4)
        ByteBuffer.wrap(pcm).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer().get(samples)
        val stream = recogniser.createStream()
        try {
            stream.acceptWaveform(samples, 16000)
            recogniser.decode(stream)
            return recogniser.getResult(stream).text
        } finally {
            stream.release()
            samples.fill(0f)
            pcm.fill(0)
        }
    }

    @JvmStatic
    @Synchronized
    fun synthesise(folder: String, text: String, speed: Float): Audio {
        val voice = voices.getOrPut(folder) {
            OfflineTts(
                assetManager = null,
                config = OfflineTtsConfig(
                    model = OfflineTtsModelConfig(
                        vits = OfflineTtsVitsModelConfig(
                            model = "$folder/model.onnx",
                            tokens = "$folder/tokens.txt",
                        ),
                        numThreads = 4,
                    ),
                ),
            )
        }
        val result = voice.generate(text, 0, speed)
        val bytes = ByteBuffer.allocate(result.samples.size * 4).order(ByteOrder.LITTLE_ENDIAN)
        bytes.asFloatBuffer().put(result.samples)
        return Audio(bytes.array(), result.sampleRate)
    }
}
