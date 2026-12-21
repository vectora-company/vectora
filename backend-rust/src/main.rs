use std::{env, error::Error, net::SocketAddr};

use vectora_backend::{Host, engine};

#[tokio::main]
async fn main() -> Result<(), Box<dyn Error>> {
    let listen: SocketAddr = env::var("VECTORA_RUST_LISTEN")?.parse()?;
    if !listen.ip().is_loopback() {
        return Err("Development host must listen on loopback".into());
    }
    let upstream: SocketAddr = env::var("VECTORA_PYTHON_BRIDGE")?.parse()?;
    let host = Host::new(upstream)?;
    let listener = tokio::net::TcpListener::bind(listen).await?;
    eprintln!(
        "Vectora Rust host listening on {} (Engine {})",
        listener.local_addr()?,
        engine::VERSION
    );
    axum::serve(listener, host.router())
        .with_graceful_shutdown(async {
            let _ = tokio::signal::ctrl_c().await;
        })
        .await?;
    Ok(())
}
