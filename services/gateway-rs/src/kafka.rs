//! rdkafka 写入：acks=all，整批等待全部 delivery 成功。
use crate::{Record, Sink, SinkFuture};
use rdkafka::ClientConfig;
use rdkafka::producer::{FutureProducer, FutureRecord};
use std::time::Duration;

pub struct KafkaSink {
    producer: FutureProducer,
    topic: String,
}

impl KafkaSink {
    pub fn new(brokers: &str, topic: &str) -> Result<Self, String> {
        let producer = ClientConfig::new()
            .set("bootstrap.servers", brokers)
            .set("acks", "all")
            .set("linger.ms", "1")
            .set("message.timeout.ms", "10000")
            .create()
            .map_err(|e| e.to_string())?;
        Ok(KafkaSink {
            producer,
            topic: topic.to_string(),
        })
    }
}

impl Sink for KafkaSink {
    fn send(&self, rs: Vec<Record>) -> SinkFuture<'_> {
        Box::pin(async move {
            let mut pending = Vec::with_capacity(rs.len());
            for r in &rs {
                let rec = FutureRecord::to(&self.topic).key(&r.key).payload(&r.value);
                let fut = self
                    .producer
                    .send_result(rec)
                    .map_err(|(e, _)| e.to_string())?;
                pending.push(fut);
            }
            for f in pending {
                match tokio::time::timeout(Duration::from_secs(15), f).await {
                    Ok(Ok(Ok(_))) => {}
                    Ok(Ok(Err((e, _)))) => return Err(e.to_string()),
                    Ok(Err(_)) => return Err("delivery 被取消".into()),
                    Err(_) => return Err("delivery 超时".into()),
                }
            }
            Ok(())
        })
    }
}
