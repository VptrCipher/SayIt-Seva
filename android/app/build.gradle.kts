plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

// sherpa-onnx Android library (not committed, 50 MB): see android/README.md.
val sherpaAar = providers.gradleProperty("sherpaAar").getOrElse("libs/sherpa-onnx-1.13.8.aar")

android {
    namespace = "org.sayit.seva"
    compileSdk = 35
    buildToolsVersion = "35.0.0"

    defaultConfig {
        applicationId = "org.sayit.seva"
        minSdk = 29
        targetSdk = 34
        versionCode = 1
        versionName = "0.1-demo"
        // -PsevaAbi=x86_64 builds for an emulator on a PC.
        ndk { abiFilters += providers.gradleProperty("sevaAbi").getOrElse("arm64-v8a") }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

// The desktop Seva code is the phone's code too: copy just what is needed.
val sevaPython = layout.buildDirectory.dir("sevaPython")
val syncSeva = tasks.register<Sync>("syncSeva") {
    from("../../src") {
        include("sayit/__init__.py", "sayit/seva/**")
        exclude("**/__pycache__/**", "**/*.wav", "**/audio/**/manifest.json")
    }
    // The model catalogue (addresses and hashes), beside the Seva code.
    from("../../src/sayit/core/asr/models/models.json") { into("sayit/seva") }
    into(sevaPython)
}

chaquopy {
    defaultConfig {
        version = "3.12"
        providers.gradleProperty("buildPython").orNull?.let { buildPython(it) }
        // Real files: the server serves web/ and reads prompts by path.
        extractPackages("sayit")
        pip {
            install("numpy==1.26.2")
            install("fastapi==0.115.14")
            // Pydantic 1 is pure Python; Pydantic 2 has no Android build.
            install("pydantic==1.10.24")
            install("uvicorn==0.34.3")
            install("websockets==13.1")
            install("platformdirs==4.5.1")
            install("indic-transliteration==2.3.83")
        }
    }
    sourceSets {
        getByName("main") { srcDir(sevaPython.get().asFile) }
    }
}

tasks.configureEach {
    if (name.startsWith("merge") && name.endsWith("PythonSources")) dependsOn(syncSeva)
}

dependencies {
    implementation(files(sherpaAar))
}
