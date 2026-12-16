plugins {
    java
    id("org.springframework.boot") version "3.5.16"
    id("io.spring.dependency-management") version "1.1.7"
    id("com.google.protobuf") version "0.9.5"
}

group = "dev.jobpulse"
version = "0.1.0"

java {
    toolchain { languageVersion = JavaLanguageVersion.of(21) }
}

repositories { mavenCentral() }

val protobufVersion = "4.31.1"

dependencies {
    implementation("org.springframework.boot:spring-boot-starter-web")
    implementation("org.springframework.boot:spring-boot-starter-validation")
    implementation("org.springframework.boot:spring-boot-starter-data-jpa")
    implementation("org.springframework.boot:spring-boot-starter-security")
    implementation("org.springframework.boot:spring-boot-starter-oauth2-resource-server")
    implementation("org.springframework.boot:spring-boot-starter-actuator")
    implementation("org.springframework.kafka:spring-kafka")
    // RocketMQ 客户端（profile=rocketmq 才启用）；5.5.1 = Maven Central 最新稳定版，2026-12-15 查询
    implementation("org.apache.rocketmq:rocketmq-client:5.5.1")
    implementation("org.springdoc:springdoc-openapi-starter-webmvc-ui:2.8.17")
    implementation("com.google.protobuf:protobuf-java:$protobufVersion")
    // MyBatis-Plus 持久层（profile=mybatis 才启用，见 docs/mybatis-vs-jpa.md）；3.5.19 = Maven Central 最新稳定版，2026-11-30 发布
    implementation("com.baomidou:mybatis-plus-spring-boot3-starter:3.5.19")
    implementation("com.baomidou:mybatis-plus-jsqlparser:3.5.19")
    runtimeOnly("org.postgresql:postgresql")
    // SQL Server 驱动（profile=mssql 才连）；13.6.3.jre11 = Maven Central 最新非 preview 版，2026-12-15 查询
    implementation("com.microsoft.sqlserver:mssql-jdbc:13.6.3.jre11")

    testImplementation("org.springframework.boot:spring-boot-starter-test")
    testImplementation("org.springframework.boot:spring-boot-testcontainers")
    testImplementation("org.springframework.kafka:spring-kafka-test")
    testImplementation("org.springframework.security:spring-security-test")
    testImplementation("org.testcontainers:junit-jupiter")
    testImplementation("org.testcontainers:postgresql")
    testImplementation("org.testcontainers:kafka")
    testImplementation("org.testcontainers:mssqlserver") // 版本由 Spring Boot BOM 管理（1.21.4）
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

tasks.withType<Test> {
    useJUnitPlatform()
    // 集成测试按需读取仓库根的 migrations/。
    systemProperty("jobpulse.migrations", file("../../migrations").absolutePath)
}

// RocketMqDeliveryIT 带 rocketmq profile，是第二个 Spring 上下文；与 Kafka 上下文同 JVM 时，
// 缓存着的 Kafka 上下文会抢同一个 job_changed 事件走 Kafka 路径，RocketMQ 的 DLT 就偶发收不到（全量运行实测 3 次失败 2 次）。
// 所以它放在独立的 Test 任务（独立 JVM），`check` 会同时跑两个任务。
tasks.test {
    exclude("**/RocketMqDeliveryIT*")
}
val rocketmqTest by tasks.registering(Test::class) {
    description = "RocketMQ 集成测试（独立 JVM，避免与 Kafka 上下文互相抢消息）"
    group = "verification"
    testClassesDirs = sourceSets.test.get().output.classesDirs
    classpath = sourceSets.test.get().runtimeClasspath
    include("**/RocketMqDeliveryIT*")
    shouldRunAfter(tasks.test)
}
tasks.check { dependsOn(rocketmqTest) }
