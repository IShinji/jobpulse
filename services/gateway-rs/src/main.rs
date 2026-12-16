//! gateway-rs：ingestion 网关。环境变量见 README.md。
use gateway_rs::{Config, NullSink, Sink, kafka::KafkaSink, router};
use std::sync::Arc;
use std::time::Duration;

fn env(k: &str, d: &str) -> String {
    std::env::var(k)
        .ok()
        .filter(|v| !v.is_empty())
        .unwrap_or_else(|| d.to_string())
}

fn num(k: &str, d: f64) -> f64 {
    env(k, "").parse().unwrap_or(d)
}

#[tokio::main]
async fn main() {
    tracing_subscriber::fmt()
        .with_writer(std::io::stderr)
        .with_env_filter(
            tracing_subscriber::EnvFilter::try_from_default_env()
                .unwrap_or_else(|_| tracing_subscriber::EnvFilter::new("info")),
        )
        .init();
    let cfg = Config {
        max_batch: num("MAX_BATCH", 500.0) as usize,
        dedup_ttl: Duration::from_secs_f64(num("DEDUP_TTL_SECS", 60.0)),
        rate_per_sec: num("RATE_PER_SEC", 0.0),
        burst: num("RATE_BURST", 1000.0),
        ..Config::default()
    };
    let sink: Arc<dyn Sink> = if env("SINK", "kafka") == "kafka" {
        match KafkaSink::new(
            &env("KAFKA_BROKERS", "localhost:19092"),
            &env("TOPIC", "jobs.ingest"),
        ) {
            Ok(k) => Arc::new(k),
            Err(e) => {
                tracing::error!("连接 Kafka 失败: {e}");
                std::process::exit(1);
            }
        }
    } else {
        Arc::new(NullSink)
    };
    let addr = env("ADDR", "127.0.0.1:8080");
    let listener = tokio::net::TcpListener::bind(&addr).await.expect("bind");
    tracing::info!("gateway-rs 启动 addr={addr}");
    axum::serve(listener, router(cfg, sink))
        .await
        .expect("serve");
}
