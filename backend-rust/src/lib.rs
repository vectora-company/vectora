//! Vectora's product host for the shared Engine and the Python compatibility bridge.

use std::net::SocketAddr;

use axum::{
    Router,
    body::Body,
    extract::{Request, State},
    http::{HeaderMap, HeaderName, StatusCode, Uri, header},
    response::{IntoResponse, Response},
    routing::{any, get},
};
use http_body_util::BodyExt;
use hyper_util::{
    client::legacy::{Client, connect::HttpConnector},
    rt::{TokioExecutor, TokioIo},
};
use vectora_protocol::{
    Capabilities, CapabilitiesBackend, Capability, EngineContract, EngineContracts,
};

/// The product uses the same public Rust contracts as other Engine consumers.
pub use vectora_engine as engine;

#[derive(Clone)]
pub struct Host {
    upstream: SocketAddr,
    client: Client<HttpConnector, Body>,
}

impl Host {
    pub fn new(upstream: SocketAddr) -> Result<Self, &'static str> {
        if !upstream.ip().is_loopback() || upstream.port() == 0 {
            return Err("Python bridge must use a loopback address and a nonzero port");
        }
        Ok(Self {
            upstream,
            client: Client::builder(TokioExecutor::new()).build_http(),
        })
    }

    pub fn router(self) -> Router {
        Router::new()
            .route("/health/live", get(liveness))
            .route("/protocol/engine/contracts", get(engine_contracts))
            .fallback(any(forward))
            .with_state(self)
    }
}

/// Report the versions of the Engine contracts linked into this host.
async fn engine_contracts(State(host): State<Host>, mut request: Request) -> Response {
    // Reuse the upstream authentication boundary before exposing the inventory.
    *request.uri_mut() = "/protocol/capabilities".parse().unwrap();
    let authenticated = forward(State(host), request).await;
    if !authenticated.status().is_success() {
        return authenticated;
    }
    let versions = [
        ("chat", engine::chat::CHAT_CONTRACT_VERSION.to_string()),
        (
            "context",
            engine::context_window::PROJECTION_VERSION.to_string(),
        ),
        ("harness", engine::harness::RUN_CONTRACT_VERSION.to_string()),
        (
            "host_identity",
            engine::harness::HOST_IDENTITY_CONTRACT_VERSION.to_string(),
        ),
        (
            "storage",
            engine::storage::STORAGE_CONTRACT_VERSION.to_string(),
        ),
        ("skills", engine::skills::SKILL_CONTRACT_VERSION.to_string()),
        ("acp", engine::acp::ACP_PROTOCOL_VERSION.to_string()),
    ];
    let inventory = EngineContracts {
        engine_version: Some(engine::VERSION.to_owned()),
        contracts: versions
            .into_iter()
            .map(|(id, version)| EngineContract {
                id: id.to_owned(),
                version,
            })
            .collect(),
    };
    let (mut parts, _) = authenticated.into_parts();
    parts.headers.remove(header::CONTENT_LENGTH);
    parts.headers.remove(header::CONTENT_ENCODING);
    match serde_json::to_vec(&inventory) {
        Ok(bytes) => Response::from_parts(parts, Body::from(bytes)),
        Err(_) => StatusCode::BAD_GATEWAY.into_response(),
    }
}

fn correlation_id(value: Option<&axum::http::HeaderValue>) -> String {
    value
        .and_then(|value| value.to_str().ok())
        .filter(|value| {
            !value.is_empty()
                && value.len() <= 128
                && value
                    .bytes()
                    .all(|byte| byte.is_ascii_alphanumeric() || b"._:-".contains(&byte))
        })
        .map(str::to_owned)
        .unwrap_or_else(|| uuid::Uuid::new_v4().to_string())
}

async fn liveness(headers: HeaderMap) -> Response {
    let mut response = axum::Json(serde_json::json!({
        "status": "live",
        "version": env!("VECTORA_PRODUCT_VERSION")
    }))
    .into_response();
    for name in ["x-correlation-id", "x-request-id"] {
        let id = correlation_id(headers.get(name));
        response.headers_mut().insert(name, id.parse().unwrap());
    }
    response
        .headers_mut()
        .insert("x-vectora-contract-version", "1".parse().unwrap());
    response
}

fn strip_hop_headers(headers: &mut HeaderMap, upgrading: bool) {
    let nominated: Vec<HeaderName> = headers
        .get(header::CONNECTION)
        .and_then(|value| value.to_str().ok())
        .unwrap_or_default()
        .split(',')
        .filter_map(|name| HeaderName::from_bytes(name.trim().as_bytes()).ok())
        .collect();
    for name in nominated {
        if !(upgrading && name == header::UPGRADE) {
            headers.remove(name);
        }
    }
    for name in [
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
    ] {
        if upgrading && matches!(name, "connection" | "upgrade") {
            continue;
        }
        headers.remove(name);
    }
}

async fn forward(State(host): State<Host>, mut request: Request) -> Response {
    let discovery = request.method() == "GET" && request.uri().path() == "/protocol/capabilities";
    let upgrading = request.headers().contains_key(header::UPGRADE);
    let incoming_upgrade = upgrading.then(|| hyper::upgrade::on(&mut request));
    let path = request
        .uri()
        .path_and_query()
        .map(|p| p.as_str())
        .unwrap_or("/");
    let uri: Uri = match format!("http://{}{path}", host.upstream).parse() {
        Ok(uri) => uri,
        Err(_) => return StatusCode::BAD_REQUEST.into_response(),
    };
    *request.uri_mut() = uri;
    strip_hop_headers(request.headers_mut(), upgrading);
    let mut response = match host.client.request(request).await {
        Ok(response) => response,
        Err(_) => return StatusCode::BAD_GATEWAY.into_response(),
    };

    if upgrading && response.status() == StatusCode::SWITCHING_PROTOCOLS {
        let upstream_upgrade = hyper::upgrade::on(&mut response);
        if let Some(incoming_upgrade) = incoming_upgrade {
            tokio::spawn(async move {
                if let (Ok(incoming), Ok(upstream)) =
                    tokio::join!(incoming_upgrade, upstream_upgrade)
                {
                    let mut incoming = TokioIo::new(incoming);
                    let mut upstream = TokioIo::new(upstream);
                    let _ = tokio::io::copy_bidirectional(&mut incoming, &mut upstream).await;
                }
            });
        }
    }
    strip_hop_headers(response.headers_mut(), upgrading);
    if discovery && response.status().is_success() {
        // The upstream authenticates the caller before the host changes its identity.
        let (mut parts, body) = response.into_parts();
        let bytes = match http_body_util::Limited::new(body, 64 * 1024)
            .collect()
            .await
        {
            Ok(body) => body.to_bytes(),
            Err(_) => return StatusCode::BAD_GATEWAY.into_response(),
        };
        let mut capabilities: Capabilities = match serde_json::from_slice(&bytes) {
            Ok(value) => value,
            Err(_) => return StatusCode::BAD_GATEWAY.into_response(),
        };
        capabilities.backend = CapabilitiesBackend::Rust;
        capabilities.capabilities.push(Capability {
            id: "engine.contracts".to_owned(),
            implemented: true,
            installed: Some(true),
            configured: None,
            authorized: None,
        });
        let bytes = match serde_json::to_vec(&capabilities) {
            Ok(bytes) => bytes,
            Err(_) => return StatusCode::BAD_GATEWAY.into_response(),
        };
        parts.headers.remove(header::CONTENT_LENGTH);
        parts.headers.remove(header::CONTENT_ENCODING);
        parts
            .headers
            .insert(header::CONTENT_TYPE, "application/json".parse().unwrap());
        return Response::from_parts(parts, Body::from(bytes));
    }
    let (parts, body) = response.into_parts();
    Response::from_parts(parts, Body::new(body))
}
