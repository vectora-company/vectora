//! Módulo `memory` do backend Rust do Vectora.
//!
//! Memória textual, RAG, vetores e context graph.
//!
//! Espelha o módulo Python `backend/memory/`. Capacidade com dono
//! Python continua terceirizada pela ponte até esta crate amadurecer
//! e passar na conformidade; aí o dono vira Rust e o módulo Python
//! correspondente é excluído no mesmo PR.

use vectora_core::{Capability, ModuleDescriptor};


/// Descritor do módulo para o registro do núcleo.
pub const MODULE: ModuleDescriptor = ModuleDescriptor {
    name: "memory",
    crate_name: Some("vectora-memory"),
    capabilities: &[
        Capability::rust("memory.vectors", 1),
        Capability::python("memory.textual", 1),
        Capability::python("memory.context-graph", 1),
        Capability::python("memory.fts", 1),
    ],
};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn descriptor_is_consistent() {
        assert_eq!(MODULE.name, "memory");
        assert!(!MODULE.capabilities.is_empty());
        for capability in MODULE.capabilities {
            assert!(capability.id.starts_with("memory."));
            assert_eq!(MODULE.owner_of(capability.id), Some(capability.owner));
        }
    }
}
