//! Módulo `chat` do backend Rust do Vectora.
//!
//! Loop de conversa, steering, subagentes e HITL.
//!
//! Espelha o módulo Python `backend/chat/`. Capacidade com dono
//! Python continua terceirizada pela ponte até esta crate amadurecer
//! e passar na conformidade; aí o dono vira Rust e o módulo Python
//! correspondente é excluído no mesmo PR.

use vectora_core::{Capability, ModuleDescriptor};


/// Descritor do módulo para o registro do núcleo.
pub const MODULE: ModuleDescriptor = ModuleDescriptor {
    name: "chat",
    crate_name: Some("vectora-chat"),
    capabilities: &[
        Capability::rust("chat.loop-state", 1),
        Capability::rust("chat.context-projection", 1),
        Capability::python("chat.execution", 1),
        Capability::python("chat.hitl", 1),
        Capability::python("chat.subagents", 1),
    ],
};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn descriptor_is_consistent() {
        assert_eq!(MODULE.name, "chat");
        assert!(!MODULE.capabilities.is_empty());
        for capability in MODULE.capabilities {
            assert!(capability.id.starts_with("chat."));
            assert_eq!(MODULE.owner_of(capability.id), Some(capability.owner));
        }
    }
}
