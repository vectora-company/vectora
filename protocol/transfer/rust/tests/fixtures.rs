use std::fs;
use vectora_transfer::{Kind, export, inspect};

#[test]
fn reads_python_fixtures() {
    let root =
        std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../tests/fixtures/transfer");
    for (name, kind, password) in [
        ("config", Kind::Config, None),
        ("users", Kind::Users, Some("fixture-password-123")),
        ("data", Kind::Data, Some("fixture-password-123")),
    ] {
        let bytes = fs::read(root.join(format!("python-{name}.vectora-{name}"))).unwrap();
        let payload = inspect(&bytes, kind, password).unwrap();
        let generated = export(kind, &payload, password, "test").unwrap();
        assert_eq!(inspect(&generated, kind, password).unwrap(), payload);
        if password.is_some() {
            assert!(inspect(&bytes, kind, Some("wrong-password")).is_err());
        }
        assert!(
            inspect(
                &bytes,
                if kind == Kind::Config {
                    Kind::Users
                } else {
                    Kind::Config
                },
                password
            )
            .is_err()
        );
    }
}
