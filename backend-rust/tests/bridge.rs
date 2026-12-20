use axum::{Router, http::StatusCode, routing::get};
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    net::TcpListener,
};
use vectora_backend::Host;

#[test]
fn rejects_non_loopback_bridge() {
    assert!(Host::new("192.0.2.1:8080".parse().unwrap()).is_err());
    assert!(Host::new("127.0.0.1:0".parse().unwrap()).is_err());
}

#[tokio::test]
async fn discovery_preserves_upstream_authentication() {
    let upstream = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = upstream.local_addr().unwrap();
    let app = Router::new().route(
        "/protocol/capabilities",
        get(|| async { (StatusCode::UNAUTHORIZED, "unauthorized") }),
    );
    let upstream_task = tokio::spawn(async move {
        axum::serve(upstream, app).await.unwrap();
    });
    let proxy = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let proxy_address = proxy.local_addr().unwrap();
    let proxy_task = tokio::spawn(async move {
        axum::serve(proxy, Host::new(address).unwrap().router())
            .await
            .unwrap();
    });
    let mut connection = tokio::net::TcpStream::connect(proxy_address).await.unwrap();
    connection
        .write_all(
            b"GET /protocol/capabilities HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n",
        )
        .await
        .unwrap();
    let mut response = String::new();
    connection.read_to_string(&mut response).await.unwrap();
    assert!(response.starts_with("HTTP/1.1 401"));
    upstream_task.abort();
    proxy_task.abort();
}

#[tokio::test]
async fn discovery_reports_rust_only_after_upstream_success() {
    let upstream = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = upstream.local_addr().unwrap();
    let app = Router::new().route(
        "/protocol/capabilities",
        get(|| async {
            axum::Json(serde_json::json!({
                "protocol_version": "1",
                "backend": "python",
                "capabilities": []
            }))
        }),
    );
    let upstream_task = tokio::spawn(async move {
        axum::serve(upstream, app).await.unwrap();
    });
    let proxy = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let proxy_address = proxy.local_addr().unwrap();
    let proxy_task = tokio::spawn(async move {
        axum::serve(proxy, Host::new(address).unwrap().router())
            .await
            .unwrap();
    });
    let mut connection = tokio::net::TcpStream::connect(proxy_address).await.unwrap();
    connection
        .write_all(
            b"GET /protocol/capabilities HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n",
        )
        .await
        .unwrap();
    let mut response = String::new();
    connection.read_to_string(&mut response).await.unwrap();
    assert!(response.starts_with("HTTP/1.1 200"));
    assert!(response.contains(r#""backend":"rust""#));
    upstream_task.abort();
    proxy_task.abort();
}

#[tokio::test]
async fn liveness_does_not_depend_on_python() {
    let proxy = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = proxy.local_addr().unwrap();
    let task = tokio::spawn(async move {
        axum::serve(
            proxy,
            Host::new("127.0.0.1:1".parse().unwrap()).unwrap().router(),
        )
        .await
        .unwrap();
    });
    let mut connection = tokio::net::TcpStream::connect(address).await.unwrap();
    connection.write_all(b"GET /health/live HTTP/1.1\r\nHost: localhost\r\nX-Correlation-ID: test-123\r\nConnection: close\r\n\r\n").await.unwrap();
    let mut response = String::new();
    connection.read_to_string(&mut response).await.unwrap();
    assert!(response.starts_with("HTTP/1.1 200"));
    assert!(response.contains("x-correlation-id: test-123"));
    assert!(response.contains(r#""status":"live""#));
    task.abort();
}

async fn read_headers(stream: &mut tokio::net::TcpStream) -> Vec<u8> {
    let mut headers = Vec::new();
    while !headers.ends_with(b"\r\n\r\n") {
        headers.push(stream.read_u8().await.unwrap());
        assert!(headers.len() < 16 * 1024);
    }
    headers
}

#[tokio::test]
async fn websocket_upgrade_tunnels_bytes() {
    let upstream = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = upstream.local_addr().unwrap();
    let upstream_task = tokio::spawn(async move {
        let (mut stream, _) = upstream.accept().await.unwrap();
        read_headers(&mut stream).await;
        stream.write_all(b"HTTP/1.1 101 Switching Protocols\r\nConnection: upgrade\r\nUpgrade: websocket\r\n\r\n").await.unwrap();
        let mut data = [0; 4];
        stream.read_exact(&mut data).await.unwrap();
        stream.write_all(&data).await.unwrap();
    });
    let proxy = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let proxy_address = proxy.local_addr().unwrap();
    let proxy_task = tokio::spawn(async move {
        axum::serve(proxy, Host::new(address).unwrap().router())
            .await
            .unwrap();
    });
    let mut connection = tokio::net::TcpStream::connect(proxy_address).await.unwrap();
    connection.write_all(b"GET /terminal HTTP/1.1\r\nHost: localhost\r\nConnection: upgrade\r\nUpgrade: websocket\r\n\r\n").await.unwrap();
    let headers = read_headers(&mut connection).await;
    assert!(headers.starts_with(b"HTTP/1.1 101"));
    connection.write_all(b"ping").await.unwrap();
    let mut data = [0; 4];
    connection.read_exact(&mut data).await.unwrap();
    assert_eq!(&data, b"ping");
    upstream_task.await.unwrap();
    proxy_task.abort();
}

#[tokio::test]
async fn streams_response_before_upstream_finishes() {
    let upstream = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = upstream.local_addr().unwrap();
    let (finish, wait) = tokio::sync::oneshot::channel();
    let upstream_task = tokio::spawn(async move {
        let (mut stream, _) = upstream.accept().await.unwrap();
        read_headers(&mut stream).await;
        stream.write_all(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nTransfer-Encoding: chunked\r\n\r\n9\r\ndata: a\n\n\r\n").await.unwrap();
        wait.await.unwrap();
        stream.write_all(b"0\r\n\r\n").await.unwrap();
    });
    let proxy = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let proxy_address = proxy.local_addr().unwrap();
    let proxy_task = tokio::spawn(async move {
        axum::serve(proxy, Host::new(address).unwrap().router())
            .await
            .unwrap();
    });
    let mut connection = tokio::net::TcpStream::connect(proxy_address).await.unwrap();
    connection
        .write_all(b"GET /stream HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
        .await
        .unwrap();
    read_headers(&mut connection).await;
    let mut received = Vec::new();
    while !received.ends_with(b"data: a\n\n") {
        received.push(
            tokio::time::timeout(std::time::Duration::from_secs(5), connection.read_u8())
                .await
                .unwrap()
                .unwrap(),
        );
        assert!(received.len() < 128);
    }
    finish.send(()).unwrap();
    upstream_task.await.unwrap();
    proxy_task.abort();
}

#[tokio::test]
async fn engine_inventory_uses_linked_contract_versions() {
    let upstream = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = upstream.local_addr().unwrap();
    let app = Router::new().route(
        "/protocol/capabilities",
        get(|| async {
            axum::Json(serde_json::json!({
                "protocol_version": "1", "backend": "python", "capabilities": []
            }))
        }),
    );
    let upstream_task = tokio::spawn(async move {
        axum::serve(upstream, app).await.unwrap();
    });
    let proxy = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address_proxy = proxy.local_addr().unwrap();
    let proxy_task = tokio::spawn(async move {
        axum::serve(proxy, Host::new(address).unwrap().router())
            .await
            .unwrap();
    });
    let mut connection = tokio::net::TcpStream::connect(address_proxy).await.unwrap();
    connection.write_all(b"GET /protocol/engine/contracts HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n").await.unwrap();
    let mut response = String::new();
    connection.read_to_string(&mut response).await.unwrap();
    assert!(response.starts_with("HTTP/1.1 200"));
    assert!(response.contains(r#""id":"chat""#));
    assert!(response.contains(r#""id":"storage""#));
    upstream_task.abort();
    proxy_task.abort();
}
