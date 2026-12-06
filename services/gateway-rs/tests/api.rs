use axum::body::Body;
use axum::http::{Request, StatusCode};
use gateway_rs::{Config, Record, Sink, SinkFuture, router};
use http_body_util::BodyExt;
use std::sync::{Arc, Mutex};
use std::time::Duration;
use tower::ServiceExt;

#[derive(Default)]
struct Mem {
    recs: Mutex<Vec<Record>>,
    fail: Mutex<bool>,
}

impl Sink for Mem {
    fn send(&self, rs: Vec<Record>) -> SinkFuture<'_> {
        Box::pin(async move {
            if *self.fail.lock().unwrap() {
                return Err("down".to_string());
            }
            self.recs.lock().unwrap().extend(rs);
            Ok(())
        })
    }
}

fn job(src: &str, id: &str) -> String {
    format!(
        r#"{{"key":"{src}:{id}","source":"{src}","source_job_id":"{id}","title":"Engineer","url":"https://jobs.example.org/{id}"}}"#
    )
}

fn cfg() -> Config {
    Config {
        max_batch: 10,
        ..Config::default()
    }
}

async fn post(app: &axum::Router, body: String) -> (StatusCode, serde_json::Value) {
    let req = Request::post("/v1/jobs")
        .header("content-type", "application/json")
        .body(Body::from(body))
        .unwrap();
    let resp = app.clone().oneshot(req).await.unwrap();
    let code = resp.status();
    let bytes = resp.into_body().collect().await.unwrap().to_bytes();
    (
        code,
        serde_json::from_slice(&bytes).unwrap_or(serde_json::Value::Null),
    )
}

#[tokio::test]
async fn accepts_batch_and_writes_keyed_records() {
    let sink = Arc::new(Mem::default());
    let app = router(cfg(), sink.clone());
    let (code, out) = post(
        &app,
        format!(r#"{{"jobs":[{},{}]}}"#, job("acme", "1"), job("acme", "2")),
    )
    .await;
    assert_eq!(code, 200);
    assert_eq!(out["accepted"], 2);
    assert_eq!(out["duplicates"], 0);
    let recs = sink.recs.lock().unwrap();
    assert_eq!(recs[0].key, b"acme:1");
    let v: serde_json::Value = serde_json::from_slice(&recs[1].value).unwrap();
    assert_eq!(v["title"], "Engineer");
}

#[tokio::test]
async fn rejects_invalid() {
    let app = router(
        Config {
            max_batch: 2,
            ..Config::default()
        },
        Arc::new(Mem::default()),
    );
    let cases = [
        r#"{"jobs":["#.to_string(),
        r#"{"jobs":[]}"#.to_string(),
        format!(
            r#"{{"jobs":[{},{},{}]}}"#,
            job("a", "1"),
            job("a", "2"),
            job("a", "3")
        ),
        r#"{"jobs":[{"key":"a:9","source":"a","source_job_id":"1","title":"x"}]}"#.to_string(),
        r#"{"jobs":[{"key":"a:1","source":"a","source_job_id":"1"}]}"#.to_string(),
    ];
    for body in cases {
        let (code, out) = post(&app, body.clone()).await;
        assert_eq!(code, 400, "{body}");
        assert!(out["error"].is_string(), "{body}");
    }
}

#[tokio::test]
async fn dedup_within_batch_and_window() {
    let sink = Arc::new(Mem::default());
    let app = router(
        Config {
            dedup_ttl: Duration::from_secs(60),
            ..cfg()
        },
        sink.clone(),
    );
    let (_, out) = post(
        &app,
        format!(r#"{{"jobs":[{},{}]}}"#, job("a", "1"), job("a", "1")),
    )
    .await;
    assert_eq!(
        (out["accepted"].as_i64(), out["duplicates"].as_i64()),
        (Some(1), Some(1))
    );
    let (_, out) = post(
        &app,
        format!(r#"{{"jobs":[{},{}]}}"#, job("a", "1"), job("a", "2")),
    )
    .await;
    assert_eq!(
        (out["accepted"].as_i64(), out["duplicates"].as_i64()),
        (Some(1), Some(1))
    );
    assert_eq!(sink.recs.lock().unwrap().len(), 2);
}

#[tokio::test]
async fn rate_limit_per_source() {
    let app = router(
        Config {
            rate_per_sec: 1.0,
            burst: 2.0,
            ..cfg()
        },
        Arc::new(Mem::default()),
    );
    assert_eq!(
        post(
            &app,
            format!(r#"{{"jobs":[{},{}]}}"#, job("a", "1"), job("a", "2"))
        )
        .await
        .0,
        200
    );
    assert_eq!(
        post(&app, format!(r#"{{"jobs":[{}]}}"#, job("a", "3")))
            .await
            .0,
        429
    );
    assert_eq!(
        post(&app, format!(r#"{{"jobs":[{}]}}"#, job("b", "1")))
            .await
            .0,
        200
    );
}

#[tokio::test]
async fn sink_error_is_503_and_not_remembered() {
    let sink = Arc::new(Mem::default());
    *sink.fail.lock().unwrap() = true;
    let app = router(
        Config {
            dedup_ttl: Duration::from_secs(60),
            ..cfg()
        },
        sink.clone(),
    );
    assert_eq!(
        post(&app, format!(r#"{{"jobs":[{}]}}"#, job("a", "1")))
            .await
            .0,
        503
    );
    *sink.fail.lock().unwrap() = false;
    let (_, out) = post(&app, format!(r#"{{"jobs":[{}]}}"#, job("a", "1"))).await;
    assert_eq!(out["accepted"], 1);
}

#[tokio::test]
async fn healthz() {
    let app = router(Config::default(), Arc::new(Mem::default()));
    let resp = app
        .oneshot(Request::get("/healthz").body(Body::empty()).unwrap())
        .await
        .unwrap();
    assert_eq!(resp.status(), 200);
}
