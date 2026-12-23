//! Módulo `files` do backend Rust do Vectora.
//!
//! Arquivos, artefatos, mídia e documentos.
//!
//! Espelha o módulo Python `backend/files/`. Capacidade com dono
//! Python continua terceirizada pela ponte até esta crate amadurecer
//! e passar na conformidade; aí o dono vira Rust e o módulo Python
//! correspondente é excluído no mesmo PR.

use vectora_core::{Capability, ModuleDescriptor};


/// Descritor do módulo para o registro do núcleo.
pub const MODULE: ModuleDescriptor = ModuleDescriptor {
    name: "files",
    crate_name: Some("vectora-files"),
    capabilities: &[
        Capability::rust("files.media-prepare", 1),
        Capability::python("files.artifacts", 1),
        Capability::python("files.documents", 1),
    ],
};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn descriptor_is_consistent() {
        assert_eq!(MODULE.name, "files");
        assert!(!MODULE.capabilities.is_empty());
        for capability in MODULE.capabilities {
            assert!(capability.id.starts_with("files."));
            assert_eq!(MODULE.owner_of(capability.id), Some(capability.owner));
        }
    }
}
