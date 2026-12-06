//! 集成测试：需要 compose 里的 Kafka。默认 ignore，用 `cargo test -- --ignored` 跑（KAFKA_BROKERS，默认 localhost:19092）。
use gateway_rs::{Record, Sink, kafka::KafkaSink};
use rdkafka::ClientConfig;
use rdkafka::Message;
use rdkafka::consumer::{Consumer, StreamConsumer};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

#[tokio::test]
#[ignore]
async fn writes_to_kafka() {
    let brokers = std::env::var("KAFKA_BROKERS").unwrap_or_else(|_| "localhost:19092".into());
    let ts = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_nanos();
    let topic = format!("gateway-rs-it-{ts}");
    let sink = KafkaSink::new(&brokers, &topic).unwrap();
    let recs = ["acme:1", "acme:2"]
        .map(|k| Record {
            key: k.into(),
            value: b"{}".to_vec(),
        })
        .to_vec();
    sink.send(recs).await.unwrap();
    let c: StreamConsumer = ClientConfig::new()
        .set("bootstrap.servers", &brokers)
        .set("group.id", format!("it-{ts}"))
        .set("auto.offset.reset", "earliest")
        .create()
        .unwrap();
    c.subscribe(&[&topic]).unwrap();
    let mut got = std::collections::HashSet::new();
    while got.len() < 2 {
        // localhost 先试 ::1 时会报一次临时的 transport 错误，跳过即可。
        if let Ok(m) = tokio::time::timeout(Duration::from_secs(20), c.recv())
            .await
            .expect("超时")
        {
            got.insert(String::from_utf8(m.key().unwrap().to_vec()).unwrap());
        }
    }
    assert!(got.contains("acme:1") && got.contains("acme:2"));
}
