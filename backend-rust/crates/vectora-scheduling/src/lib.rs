//! Módulo `scheduling` do backend Rust do Vectora.
//!
//! Rotinas, automações e tarefas agendadas.
//!
//! Espelha o módulo Python `backend/scheduling/`. Capacidade com dono
//! Python continua terceirizada pela ponte até esta crate amadurecer
//! e passar na conformidade; aí o dono vira Rust e o módulo Python
//! correspondente é excluído no mesmo PR.

use vectora_core::{Capability, ModuleDescriptor};


/// Descritor do módulo para o registro do núcleo.
pub const MODULE: ModuleDescriptor = ModuleDescriptor {
    name: "scheduling",
    crate_name: Some("vectora-scheduling"),
    capabilities: &[
        Capability::python("scheduling.routines", 1),
        Capability::python("scheduling.automations", 1),
    ],
};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn descriptor_is_consistent() {
        assert_eq!(MODULE.name, "scheduling");
        assert!(!MODULE.capabilities.is_empty());
        for capability in MODULE.capabilities {
            assert!(capability.id.starts_with("scheduling."));
            assert_eq!(MODULE.owner_of(capability.id), Some(capability.owner));
        }
    }
}
