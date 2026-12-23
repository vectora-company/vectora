//! Módulo `storage` do backend Rust do Vectora.
//!
//! SQLite, KV, fila, pubsub e backup.
//!
//! Espelha o módulo Python `backend/storage/`. Capacidade com dono
//! Python continua terceirizada pela ponte até esta crate amadurecer
//! e passar na conformidade; aí o dono vira Rust e o módulo Python
//! correspondente é excluído no mesmo PR.

use vectora_core::{Capability, ModuleDescriptor};

pub use vectora_engine::storage;

/// Descritor do módulo para o registro do núcleo.
pub const MODULE: ModuleDescriptor = ModuleDescriptor {
    name: "storage",
    crate_name: Some("vectora-storage"),
    capabilities: &[
        Capability::rust("storage.ledger", 1),
        Capability::rust("storage.kv", 1),
        Capability::rust("storage.queue", 1),
        Capability::rust("storage.pubsub", 1),
        Capability::python("storage.product-schema", 1),
        Capability::python("storage.backup-manifest", 1),
    ],
};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn descriptor_is_consistent() {
        assert_eq!(MODULE.name, "storage");
        assert!(!MODULE.capabilities.is_empty());
        for capability in MODULE.capabilities {
            assert!(capability.id.starts_with("storage."));
            assert_eq!(MODULE.owner_of(capability.id), Some(capability.owner));
        }
    }
}
