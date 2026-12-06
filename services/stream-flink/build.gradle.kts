plugins {
    java
    application
    id("com.google.protobuf") version "0.9.5"
}

group = "dev.jobpulse"
version = "0.1.0"

java {
    toolchain { languageVersion = JavaLanguageVersion.of(21) }
}

repositories { mavenCentral() }

val flinkVersion = "1.20.3"
val protobufVersion = "4.31.1"

dependencies {
    implementation("org.apache.flink:flink-streaming-java:$flinkVersion")
    implementation("org.apache.flink:flink-clients:$flinkVersion")
    implementation("org.apache.flink:flink-connector-kafka:3.4.0-1.20")
    implementation("org.apache.flink:flink-connector-base:$flinkVersion")
    implementation("com.google.protobuf:protobuf-java:$protobufVersion")
    runtimeOnly("org.slf4j:slf4j-simple:1.7.36")

    testImplementation("org.apache.flink:flink-streaming-java:$flinkVersion:tests")
    testImplementation("org.apache.flink:flink-runtime:$flinkVersion:tests")
    testImplementation("org.apache.flink:flink-test-utils:$flinkVersion")
    testImplementation(platform("org.testcontainers:testcontainers-bom:1.21.4"))
    testImplementation("org.testcontainers:kafka")
    testImplementation("org.testcontainers:junit-jupiter")
    // testcontainers 的 docker 客户端运行时要 commons-codec，Flink 依赖树里没有。
    testRuntimeOnly("commons-codec:commons-codec:1.17.1")
    testImplementation(platform("org.junit:junit-bom:5.11.4"))
    testImplementation("org.junit.jupiter:junit-jupiter")
    testRuntimeOnly("org.junit.platform:junit-platform-launcher")
}

// 契约只读引用仓库根的 contracts/proto，不复制。
sourceSets {
    main {
        proto { srcDir("../../contracts/proto") }
    }
}

protobuf {
    protoc { artifact = "com.google.protobuf:protoc:$protobufVersion" }
}

application {
    mainClass = "dev.jobpulse.stream.JobChangeJob"
    // Flink 1.20 在 JDK 17+ 上需要打开这些模块。
    applicationDefaultJvmArgs = listOf(
        "--add-opens=java.base/java.util=ALL-UNNAMED",
        "--add-opens=java.base/java.lang=ALL-UNNAMED",
    )
}

tasks.withType<Test> {
    useJUnitPlatform()
    jvmArgs("--add-opens=java.base/java.util=ALL-UNNAMED", "--add-opens=java.base/java.lang=ALL-UNNAMED")
}
