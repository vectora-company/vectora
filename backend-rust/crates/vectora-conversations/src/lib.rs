//! Módulo `conversations` do backend Rust do Vectora.
//!
//! Threads, mensagens, branch e aprovações.
//!
//! Espelha o módulo Python `backend/conversations/`. Capacidade com dono
//! Python continua terceirizada pela ponte até esta crate amadurecer
//! e passar na conformidade; aí o dono vira Rust e o módulo Python
//! correspondente é excluído no mesmo PR.

use vectora_core::{Capability, ModuleDescriptor};


/// Descritor do módulo para o registro do núcleo.
pub const MODULE: ModuleDescriptor = ModuleDescriptor {
    name: "conversations",
    crate_name: Some("vectora-conversations"),
    capabilities: &[
        Capability::rust("conversations.event-log", 1),
        Capability::python("conversations.threads", 1),
        Capability::python("conversations.branches", 1),
        Capability::python("conversations.approvals", 1),
    ],
};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn descriptor_is_consistent() {
        assert_eq!(MODULE.name, "conversations");
        assert!(!MODULE.capabilities.is_empty());
        for capability in MODULE.capabilities {
            assert!(capability.id.starts_with("conversations."));
            assert_eq!(MODULE.owner_of(capability.id), Some(capability.owner));
        }
    }
}
