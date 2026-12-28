//! Módulo `models` do backend Rust do Vectora.
//!
//! Modelos e providers unificados sobre a Engine: chat, embeddings, rerank, decisão, transcrição e imagem, sem crate de provider duplicada.
//!
//! Espelha o módulo Python `backend/models/`. Capacidade com dono
//! Python continua terceirizada pela ponte até esta crate amadurecer
//! e passar na conformidade; aí o dono vira Rust e o módulo Python
//! correspondente é excluído no mesmo PR.

use vectora_core::{Capability, ModuleDescriptor};

/// Fachada única para a Engine.
pub use vectora_engine::{chat, decisions, llm};

/// Descritor do módulo para o registro do núcleo.
pub const MODULE: ModuleDescriptor = ModuleDescriptor {
    name: "models",
    crate_name: Some("vectora-models"),
    capabilities: &[
        Capability::rust("models.chat", 1),
        Capability::rust("models.embeddings", 1),
        Capability::rust("models.rerank", 1),
        Capability::rust("models.decision", 1),
        Capability::rust("models.transcription", 1),
        Capability::rust("models.image", 1),
        Capability::python("models.provider-catalog", 1),
        Capability::python("models.sidecars", 1),
    ],
};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn descriptor_is_consistent() {
        assert_eq!(MODULE.name, "models");
        assert!(!MODULE.capabilities.is_empty());
        for capability in MODULE.capabilities {
            assert!(capability.id.starts_with("models."));
            assert_eq!(MODULE.owner_of(capability.id), Some(capability.owner));
        }
    }
}
