//! ingestion 网关：接收岗位批量写入（JSON），校验、按 key 去重、按 source 限流，写入 Sink（Kafka）。
//! 接口与 services/gateway-go 一致，见 README.md。

use axum::extract::{DefaultBodyLimit, State};
use axum::http::StatusCode;
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use serde::{Deserialize, Serialize};
use serde_json::json;
use std::collections::{HashMap, HashSet};
use std::future::Future;
use std::pin::Pin;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

pub mod kafka;

/// 对应 contracts/proto/jobpulse/v1/job.proto 的 Job（JSON 用原始 snake_case 字段名）。
#[derive(Debug, Deserialize, Serialize)]
pub struct Job {
    #[serde(default)]
    pub key: String,
    #[serde(default)]
    pub source: String,
    #[serde(default)]
    pub source_job_id: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub code: String,
    #[serde(default)]
    pub title: String,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub cities: Vec<String>,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub state: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub country: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub category: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub recruit_type: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub description: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub requirement: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub url: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub published_at: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub first_seen_at: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub last_seen_at: String,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub online: bool,
}

#[derive(Deserialize)]
struct IngestReq {
    jobs: Vec<Job>,
}

#[derive(Debug, Clone)]
pub struct Record {
    pub key: Vec<u8>,
    pub value: Vec<u8>,
}

pub type SinkFuture<'a> = Pin<Box<dyn Future<Output = Result<(), String>> + Send + 'a>>;

pub trait Sink: Send + Sync + 'static {
    /// 整批成功才返回 Ok。
    fn send(&self, rs: Vec<Record>) -> SinkFuture<'_>;
}

/// 丢弃记录，只用于隔离网关自身开销的压测。
pub struct NullSink;

impl Sink for NullSink {
    fn send(&self, _: Vec<Record>) -> SinkFuture<'_> {
        Box::pin(async { Ok(()) })
    }
}

#[derive(Debug, Clone)]
pub struct Config {
    pub max_batch: usize,
    pub max_body: usize,
    /// 0 = 不跨请求去重（批内仍去重）。
    pub dedup_ttl: Duration,
    /// 每个 source 每秒条数，0 = 不限流。
    pub rate_per_sec: f64,
    pub burst: f64,
}

impl Default for Config {
    fn default() -> Self {
        Config {
            max_batch: 500,
            max_body: 8 << 20,
            dedup_ttl: Duration::ZERO,
            rate_per_sec: 0.0,
            burst: 1000.0,
        }
    }
}

struct Bucket {
    tokens: f64,
    last: Instant,
}

#[derive(Default)]
struct Inner {
    seen: HashMap<String, Instant>,
    buckets: HashMap<String, Bucket>,
    sweep: Option<Instant>,
}

struct AppState {
    cfg: Config,
    sink: Arc<dyn Sink>,
    inner: Mutex<Inner>,
}

pub fn router(cfg: Config, sink: Arc<dyn Sink>) -> Router {
    let limit = cfg.max_body;
    let st = Arc::new(AppState {
        cfg,
        sink,
        inner: Mutex::new(Inner::default()),
    });
    Router::new()
        .route("/healthz", get(|| async { "ok" }))
        .route("/v1/jobs", post(ingest))
        .layer(DefaultBodyLimit::max(limit))
        .with_state(st)
}

fn fail(code: StatusCode, msg: impl Into<String>) -> Response {
    (code, Json(json!({ "error": msg.into() }))).into_response()
}

fn validate(j: &Job) -> Result<(), &'static str> {
    if j.source.is_empty() || j.source_job_id.is_empty() {
        return Err("source 与 source_job_id 必填");
    }
    if j.key.len() != j.source.len() + 1 + j.source_job_id.len()
        || !j.key.starts_with(&j.source)
        || !j.key[j.source.len()..].starts_with(':')
        || !j.key.ends_with(&j.source_job_id)
    {
        return Err("key 必须等于 source:source_job_id");
    }
    if j.title.is_empty() {
        return Err("title 必填");
    }
    Ok(())
}

async fn ingest(State(st): State<Arc<AppState>>, body: axum::body::Bytes) -> Response {
    let req: IngestReq = match serde_json::from_slice(&body) {
        Ok(r) => r,
        Err(e) => return fail(StatusCode::BAD_REQUEST, format!("JSON 无法解析: {e}")),
    };
    let n = req.jobs.len();
    if n == 0 || n > st.cfg.max_batch {
        return fail(
            StatusCode::BAD_REQUEST,
            format!("jobs 条数须在 1..{}", st.cfg.max_batch),
        );
    }
    let mut per_source: HashMap<&str, f64> = HashMap::new();
    for (i, j) in req.jobs.iter().enumerate() {
        if let Err(e) = validate(j) {
            return fail(StatusCode::BAD_REQUEST, format!("jobs[{i}]: {e}"));
        }
        *per_source.entry(j.source.as_str()).or_default() += 1.0;
    }

    let now = Instant::now();
    let ttl = st.cfg.dedup_ttl;
    let mut recs = Vec::with_capacity(n);
    {
        let mut inner = st.inner.lock().unwrap();
        if !take_tokens(&mut inner, &st.cfg, &per_source, now) {
            return fail(StatusCode::TOO_MANY_REQUESTS, "超过 source 限流");
        }
        sweep_seen(&mut inner, ttl, now);
        let mut batch = HashSet::with_capacity(n);
        for j in &req.jobs {
            if !batch.insert(j.key.as_str()) {
                continue;
            }
            if !ttl.is_zero()
                && inner
                    .seen
                    .get(&j.key)
                    .is_some_and(|t| now.duration_since(*t) < ttl)
            {
                continue;
            }
            recs.push(Record {
                key: j.key.clone().into_bytes(),
                value: serde_json::to_vec(j).unwrap_or_default(),
            });
        }
    }
    let accepted = recs.len();
    if accepted > 0 {
        let keys: Vec<Vec<u8>> = if ttl.is_zero() {
            Vec::new()
        } else {
            recs.iter().map(|r| r.key.clone()).collect()
        };
        if let Err(e) = st.sink.send(recs).await {
            return fail(
                StatusCode::SERVICE_UNAVAILABLE,
                format!("写 Kafka 失败: {e}"),
            );
        }
        if !keys.is_empty() {
            let mut inner = st.inner.lock().unwrap();
            for k in keys {
                inner
                    .seen
                    .insert(String::from_utf8(k).unwrap_or_default(), now);
            }
        }
    }
    Json(json!({ "accepted": accepted, "duplicates": n - accepted })).into_response()
}

/// 原子地为每个 source 扣令牌；任一不足则全部不扣。
fn take_tokens(inner: &mut Inner, cfg: &Config, need: &HashMap<&str, f64>, now: Instant) -> bool {
    if cfg.rate_per_sec <= 0.0 {
        return true;
    }
    for s in need.keys() {
        let b = inner.buckets.entry((*s).to_string()).or_insert(Bucket {
            tokens: cfg.burst,
            last: now,
        });
        b.tokens =
            (b.tokens + now.duration_since(b.last).as_secs_f64() * cfg.rate_per_sec).min(cfg.burst);
        b.last = now;
    }
    if need.iter().any(|(s, n)| inner.buckets[*s].tokens < *n) {
        return false;
    }
    for (s, n) in need {
        if let Some(b) = inner.buckets.get_mut(*s) {
            b.tokens -= n;
        }
    }
    true
}

/// 每个 TTL 周期清一次过期 key，防止内存无限增长。
fn sweep_seen(inner: &mut Inner, ttl: Duration, now: Instant) {
    if ttl.is_zero() || inner.sweep.is_some_and(|t| now.duration_since(t) < ttl) {
        return;
    }
    inner.sweep = Some(now);
    inner.seen.retain(|_, t| now.duration_since(*t) < ttl);
}
