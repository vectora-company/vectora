use serde_json::json;
use vectora_protocol::{Capabilities, CapabilitiesBackend, CapabilitiesProtocolVersion};

#[test]
fn discovery_round_trips() {
    let payload = json!({
        "protocol_version": "1",
        "backend": "rust",
        "capabilities": [{
            "id": "chat.stream",
            "implemented": true,
            "installed": null,
            "configured": null,
            "authorized": null
        }]
    });
    let discovery: Capabilities = serde_json::from_value(payload.clone()).unwrap();
    assert_eq!(discovery.backend, CapabilitiesBackend::Rust);
    assert_eq!(discovery.protocol_version, CapabilitiesProtocolVersion::V1);
    assert_eq!(serde_json::to_value(discovery).unwrap(), payload);
}

#[test]
fn rejects_unknown_protocol_version() {
    assert!(serde_json::from_value::<Capabilities>(json!({
        "protocol_version": "2", "backend": "rust", "capabilities": []
    }))
    .is_err());
}
