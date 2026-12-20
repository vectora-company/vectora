use std::{env, error::Error, net::SocketAddr};

use vectora_backend::{Host, engine};

#[tokio::main]
async fn main() -> Result<(), Box<dyn Error>> {
    let listen: SocketAddr = env::var("VECTORA_RUST_LISTEN")?.parse()?;
    if !listen.ip().is_loopback() {
        return Err("Development host must listen on loopback".into());
    }
    let upstream: SocketAddr = env::var("VECTORA_PYTHON_BRIDGE")?.parse()?;
    let mut host = Host::new(upstream)?;
    match (
        env::var("VECTORA_ENGINE_PROVIDER_BASE_URL").ok(),
        env::var("VECTORA_ENGINE_PROVIDER_MODEL").ok(),
    ) {
        (Some(url), Some(model)) => {
            host =
                host.with_provider(url, model, env::var("VECTORA_ENGINE_PROVIDER_API_KEY").ok())?;
        }
        (None, None) => {}
        _ => return Err("Configure both provider URL and model".into()),
    }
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
