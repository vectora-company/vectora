//! Vectora's product host for the shared Engine and the Python compatibility bridge.

use std::net::SocketAddr;

use axum::{
    Router,
    body::Body,
    extract::{Request, State},
    http::{HeaderMap, HeaderName, StatusCode, Uri, header},
    response::{IntoResponse, Response},
    routing::{any, get, post},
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
            .route(
                "/protocol/engine/context/project-byte-bounded",
                post(project_context),
            )
            .route("/protocol/engine/chat/stream", post(engine_chat_stream))
            .fallback(any(forward))
            .with_state(self)
    }
}

async fn authenticate(host: &Host, headers: &HeaderMap) -> Result<(), Response> {
    // Authenticate through the product's existing boundary without forwarding
    // the projection body or executing a provider request.
    let mut auth = Request::builder()
        .method("GET")
        .uri(format!("http://{}/protocol/capabilities", host.upstream));
    for name in [header::AUTHORIZATION, header::COOKIE] {
        if let Some(value) = headers.get(&name) {
            auth = auth.header(name, value);
        }
    }
    let auth = match auth.body(Body::empty()) {
        Ok(request) => request,
        Err(_) => return Err(StatusCode::BAD_REQUEST.into_response()),
    };
    let authenticated = match host.client.request(auth).await {
        Ok(response) => response,
        Err(_) => return Err(StatusCode::BAD_GATEWAY.into_response()),
    };
    if !authenticated.status().is_success() {
        let (parts, body) = authenticated.into_parts();
        return Err(Response::from_parts(parts, Body::new(body)));
    }
    Ok(())
}

/// Explicit byte-bounded projection. Callers must choose it only for models
/// whose tokenizer satisfies the Engine's byte-bound assumption.
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
struct ProjectionRequest {
    chat: engine::chat::ChatRequest,
    budget: engine::context_window::ContextBudget,
}

async fn project_context(State(host): State<Host>, request: Request) -> Response {
    if let Err(response) = authenticate(&host, request.headers()).await {
        return response;
    }
    let json = request
        .headers()
        .get(header::CONTENT_TYPE)
        .and_then(|value| value.to_str().ok())
        .and_then(|value| value.split(';').next())
        .is_some_and(|value| value.trim().eq_ignore_ascii_case("application/json"));
    if !json {
        return StatusCode::UNSUPPORTED_MEDIA_TYPE.into_response();
    }
    let bytes = match axum::body::to_bytes(request.into_body(), 256 * 1024).await {
        Ok(bytes) => bytes,
        Err(_) => return StatusCode::PAYLOAD_TOO_LARGE.into_response(),
    };
    let mut input: ProjectionRequest = match serde_json::from_slice(&bytes) {
        Ok(input) => input,
        Err(_) => return StatusCode::BAD_REQUEST.into_response(),
    };
    if input.chat.contract_version != engine::chat::CHAT_CONTRACT_VERSION {
        return (
            StatusCode::UNPROCESSABLE_ENTITY,
            axum::Json(serde_json::json!({
                "code": "CONTRACT_VERSION", "message": "Unsupported chat contract version"
            })),
        )
            .into_response();
    }
    match engine::context_window::project_byte_bounded_request(&mut input.chat, input.budget) {
        Ok(projection) => axum::Json(serde_json::json!({
            "projection": projection,
            "chat": input.chat
        }))
        .into_response(),
        Err(error) => (
            StatusCode::UNPROCESSABLE_ENTITY,
            axum::Json(serde_json::json!({
                "code": "CONTEXT_PROJECTION", "message": error.to_string()
            })),
        )
            .into_response(),
    }
}

/// Destination policy for provider calls made by the host.
///
/// The caller chooses the provider, so the host must not become a proxy into
/// the local network: plain HTTP is only accepted on loopback, public
/// destinations require HTTPS, credentials embedded in the URL are refused,
/// and private, link-local, unspecified or multicast addresses are refused.
/// Hostnames are not resolved here; a public name that resolves to a private
/// address remains the responsibility of the network boundary.
pub fn validate_provider_base_url(value: &str) -> Result<(), &'static str> {
    let uri: Uri = value.parse().map_err(|_| "invalid provider URL")?;
    let scheme = uri.scheme_str().ok_or("invalid provider URL")?;
    if scheme != "http" && scheme != "https" {
        return Err("provider URL must use http or https");
    }
    let authority = uri.authority().ok_or("invalid provider URL")?;
    if authority.as_str().contains('@') {
        return Err("provider URL must not embed credentials");
    }
    let host = authority.host();
    if host.is_empty() {
        return Err("invalid provider URL");
    }
    if let Ok(address) = host
        .trim_start_matches('[')
        .trim_end_matches(']')
        .parse::<std::net::IpAddr>()
    {
        if address.is_loopback() {
            return Ok(());
        }
        let blocked = match address {
            std::net::IpAddr::V4(v4) => {
                v4.is_private()
                    || v4.is_link_local()
                    || v4.is_unspecified()
                    || v4.is_multicast()
                    || v4.is_broadcast()
                    || v4.is_documentation()
            }
            std::net::IpAddr::V6(v6) => {
                v6.is_unspecified()
                    || v6.is_multicast()
                    || v6.is_unique_local()
                    || v6.is_unicast_link_local()
                    || v6.segments()[..2] == [0x2001, 0x0db8]
            }
        };
        if blocked {
            return Err("provider URL must not target a private address");
        }
        if scheme != "https" {
            return Err("public provider URL must use https");
        }
        return Ok(());
    }
    let lower = host.to_ascii_lowercase();
    if lower == "localhost" || lower.ends_with(".localhost") {
        return Ok(());
    }
    if !lower.contains('.')
        || lower.ends_with(".local")
        || lower.ends_with(".internal")
        || lower.ends_with(".lan")
        || lower.ends_with(".home")
        || lower.ends_with(".corp")
    {
        return Err("provider URL must not target a local name");
    }
    if scheme != "https" {
        return Err("public provider URL must use https");
    }
    Ok(())
}

#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
struct EngineChatRequest {
    base_url: String,
    chat: engine::chat::ChatRequest,
}

/// Streams Engine events. Tool calls are returned as data and never executed here.
async fn engine_chat_stream(State(host): State<Host>, request: Request) -> Response {
    use axum::response::sse::{Event, Sse};
    use futures_util::StreamExt;
    use std::convert::Infallible;

    if let Err(response) = authenticate(&host, request.headers()).await {
        return response;
    }
    let json = request
        .headers()
        .get(header::CONTENT_TYPE)
        .and_then(|value| value.to_str().ok())
        .and_then(|value| value.split(';').next())
        .is_some_and(|value| value.trim().eq_ignore_ascii_case("application/json"));
    if !json {
        return StatusCode::UNSUPPORTED_MEDIA_TYPE.into_response();
    }
    let bytes = match axum::body::to_bytes(request.into_body(), 256 * 1024).await {
        Ok(bytes) => bytes,
        Err(_) => return StatusCode::PAYLOAD_TOO_LARGE.into_response(),
    };
    let input: EngineChatRequest = match serde_json::from_slice(&bytes) {
        Ok(input) => input,
        Err(_) => return StatusCode::BAD_REQUEST.into_response(),
    };
    if let Err(message) = validate_provider_base_url(&input.base_url) {
        return (
            StatusCode::BAD_REQUEST,
            axum::Json(serde_json::json!({
                "code": "PROVIDER_CONFIGURATION", "message": message
            })),
        )
            .into_response();
    }
    let mut config = engine::chat::OpenAiCompatibleConfig::new(input.base_url);
    // The key comes from the host environment, never from the request body,
    // so a caller cannot make the host send a chosen credential elsewhere.
    if let Ok(key) = std::env::var("VECTORA_ENGINE_PROVIDER_API_KEY") {
        if !key.is_empty() {
            config = config.api_key(key);
        }
    }
    let client =
        match engine::chat::OpenAiCompatibleClient::new(config) {
            Ok(client) => client,
            Err(_) => return (
                StatusCode::BAD_REQUEST,
                axum::Json(serde_json::json!({
                    "code": "PROVIDER_CONFIGURATION", "message": "Invalid provider configuration"
                })),
            )
                .into_response(),
        };
    let stream = match client.stream(input.chat).await {
        Ok(stream) => stream,
        Err(error) => {
            return (
                StatusCode::BAD_GATEWAY,
                axum::Json(serde_json::json!({
                    "code": "PROVIDER_STREAM", "message": error.to_string()
                })),
            )
                .into_response();
        }
    };
    let events = stream.map(|result| {
        let event = match result {
            Ok(event) => Event::default().json_data(event),
            Err(error) => Event::default().json_data(serde_json::json!({
                "code": "PROVIDER_STREAM", "message": error.to_string()
            })),
        };
        Ok::<_, Infallible>(event.unwrap_or_else(|_| Event::default().event("encoding_error")))
    });
    Sse::new(events).into_response()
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
        capabilities.capabilities.push(Capability {
            id: "engine.context.project_byte_bounded".to_owned(),
            implemented: true,
            installed: Some(true),
            configured: None,
            authorized: None,
        });
        capabilities.capabilities.push(Capability {
            id: "engine.chat.stream".to_owned(),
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
