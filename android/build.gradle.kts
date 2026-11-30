plugins {
    id("com.android.application") version "8.9.2" apply false
    id("org.jetbrains.kotlin.android") version "2.1.20" apply false
    id("com.chaquo.python") version "17.2.0" apply false
}

// -PsevaBuildDir=<folder> keeps build output off a full system drive.
providers.gradleProperty("sevaBuildDir").orNull?.let { root ->
    allprojects { layout.buildDirectory.set(file("$root/${project.name}")) }
}
